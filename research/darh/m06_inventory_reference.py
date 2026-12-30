"""Synthetic M06 inventory binding experiment; never reads or writes a guest."""
from dataclasses import dataclass, replace
from itertools import product

from frame_reference import Capture, Dependency, Leaf, Span, P, PHYS, VBASE
from frame_reference import intersects, normalize, physical_limit, review

@dataclass(frozen=True)
class Scope:
    boot: str
    digest: str
    revision: int
    root: int

@dataclass(frozen=True)
class Plan:
    scope: Scope
    candidate: tuple
    # Independently supplied finite manifest, not discovered by this model.
    extents: tuple  # (role, expected virtual byte span)
    tables: tuple  # expected inherited table frame addresses, including root

@dataclass(frozen=True)
class Row:
    scope: Scope
    dependency: Dependency

@dataclass(frozen=True)
class Table:
    scope: Scope
    frame: int

@dataclass(frozen=True)
class Observation:
    scope: Scope
    candidate: tuple
    rows: tuple
    tables: tuple
    complete: bool
    sealed: bool

def eligible(plan, obs, bits=40):
    """Review-only result, conditional on independently known, truthful inputs."""
    try:
        if (obs.scope != plan.scope or obs.complete is not True
                or obs.sealed is not True):
            return False
        # No missing, additional, duplicate or shortened role extents.
        expected = dict(plan.extents)
        actual = {r.dependency.name: r.dependency.span for r in obs.rows}
        if (not expected or len(expected) != len(plan.extents)
                or len(actual) != len(obs.rows) or actual != expected):
            return False
        if any(r.scope != plan.scope for r in (*obs.rows, *obs.tables)):
            return False
        frames = tuple(t.frame for t in obs.tables)
        if (len(set(plan.tables)) != len(plan.tables)
                or len(set(frames)) != len(frames)
                or set(frames) != set(plan.tables)
                or plan.scope.root not in frames):
            return False
        limit = physical_limit(bits)
        if any(type(f) is not int or not (0 < f <= limit-P) or f % P
               for f in frames):
            return False
        candidate = normalize(obs.candidate, bits)
        if any(intersects(c, Span(f, f+P)) for f in frames for c in candidate):
            return False
        s = obs.scope
        c = Capture(s.boot, s.digest, s.revision, s.root, obs.candidate,
                    tuple(r.dependency for r in obs.rows), obs.complete, obs.sealed)
        s = plan.scope
        expected_capture = Capture(s.boot, s.digest, s.revision, s.root,
                                   plan.candidate, (), True, True)
        return review(c, expected_capture, bits)
    except (AttributeError, TypeError, ValueError):
        return False

def fixture():
    # Arbitrary synthetic coordinates, not values extracted from QEMU.
    scope = Scope("capture-a", "a"*64, 7, PHYS+20*P)
    roles = ("KernelState", "RSP", "code", "rodata", "data-bss",
             "GDT", "IDT", "TSS", "IST1", "fault-path", "boot-metadata")
    rows = []
    for i, role in enumerate(roles):
        va = VBASE + (2*i)*P
        pa = PHYS + (128+2*i)*P
        # A split-page 3,616-byte object, or one eight-byte extent.
        span = Span(va+P-512, va+P-512+3616) if i == 0 else Span(va, va+8)
        leaves = (Leaf(va, pa, P), Leaf(va+P, pa+P, P)) if i == 0 else (Leaf(va, pa, P),)
        rows.append(Row(scope, Dependency(role, span, leaves)))
    candidate = (Span(PHYS, PHYS+16*P),)
    table_frames = (scope.root, PHYS+21*P, PHYS+22*P, PHYS+23*P)
    plan = Plan(scope, candidate, tuple((r.dependency.name, r.dependency.span) for r in rows), table_frames)
    obs = Observation(scope, candidate, tuple(rows), tuple(Table(scope, f) for f in table_frames), True, True)
    return plan, obs

def modify_row(obs, index, **changes):
    rows = list(obs.rows)
    rows[index] = replace(rows[index], **changes)
    return replace(obs, rows=tuple(rows))

def controls():
    plan, obs = fixture()
    assert eligible(plan, obs)
    s = obs.scope
    state = obs.rows[0].dependency
    # Complete expected table list may include a non-root table on the candidate.
    child = PHYS + 9*P
    overlapping_plan = replace(plan, tables=(*plan.tables[:-1], child))
    overlapping_obs = replace(obs, tables=(*obs.tables[:-1], Table(s, child)))
    # VA-disjoint second page physically aliases the candidate's last frame.
    tail = replace(state.leaves[1], physical=PHYS+15*P)
    cases = {
        "missing state": replace(obs, rows=obs.rows[1:]),
        "missing RSP": replace(obs, rows=(obs.rows[0], *obs.rows[2:])),
        "duplicate role": replace(obs, rows=(*obs.rows, obs.rows[0])),
        "unknown role": modify_row(obs, 0, dependency=replace(state, name="other")),
        "shortened state": modify_row(obs, 0, dependency=replace(state, span=Span(state.span.start, state.span.end-1))),
        "missing tail mapping": modify_row(obs, 0, dependency=replace(state, leaves=state.leaves[:1])),
        "tail physical alias": modify_row(obs, 0, dependency=replace(state, leaves=(state.leaves[0], tail))),
        "stale row": modify_row(obs, 0, scope=replace(s, revision=s.revision-1)),
        "wrong boot row": modify_row(obs, 1, scope=replace(s, boot="capture-b")),
        "wrong image row": modify_row(obs, 1, scope=replace(s, digest="b"*64)),
        "wrong root row": modify_row(obs, 1, scope=replace(s, root=s.root+P)),
        "missing child": replace(obs, tables=obs.tables[:-1]),
        "duplicate child": replace(obs, tables=(*obs.tables, obs.tables[-1])),
        "stale child": replace(obs, tables=(*obs.tables[:-1], replace(obs.tables[-1], scope=replace(s,revision=6)))),
        "wrong candidate": replace(obs, candidate=(Span(PHYS,PHYS+15*P),)),
        "wrong snapshot": replace(obs, scope=replace(s, revision=6)),
        "open": replace(obs, sealed=False),
        "incomplete": replace(obs, complete=False),
    }
    for name, altered in cases.items():
        assert not eligible(plan, altered), name
    assert not eligible(overlapping_plan, overlapping_obs), "child overlap even with root disjoint"
    descriptor = (Span(PHYS, PHYS+107*P),)
    assert not eligible(replace(plan,candidate=descriptor),replace(obs,candidate=descriptor)), "root overlap"
    # Demonstrate the boundary: v1 alone deliberately trusts the completeness bit.
    bare = Capture(s.boot,s.digest,s.revision,s.root,obs.candidate,(),True,True)
    assert review(bare,bare), "v1 alone accepts an asserted empty inventory"
    assert not eligible(plan,replace(obs,rows=())), "manifest requires roles"
    # Table frames must be page-aligned and within physical address limits.
    bad_tables = (*plan.tables[:-1], plan.tables[-1] + 1)
    assert not eligible(
        replace(plan, tables=bad_tables),
        replace(obs, tables=(*obs.tables[:-1], Table(s, bad_tables[-1]))),
    ), "unaligned table"
    # Nonvacuity: order of independently identified rows/tables is immaterial.
    assert eligible(plan,replace(obs,rows=obs.rows[::-1],tables=obs.tables[::-1]))
    return len(cases)+4, 2

def sweep():
    plan, obs = fixture()
    count = accepted = 0
    # Eight orthogonal faults; each bit flips one supplied evidence field.
    for flags in product((False,True),repeat=8):
        altered = obs
        if flags[0]: altered=replace(altered, rows=altered.rows[:-1])
        if flags[1]: altered=modify_row(altered,0,scope=replace(obs.scope,boot="capture-b"))
        if flags[2]: altered=replace(altered,tables=altered.tables[:-1])
        if flags[3]: altered=replace(altered,scope=replace(obs.scope,revision=6))
        if flags[4]: altered=replace(altered,complete=False)
        if flags[5]: altered=replace(altered,sealed=False)
        if flags[6]: altered=replace(altered,candidate=(Span(PHYS,PHYS+15*P),))
        if flags[7]: altered=replace(altered,tables=(*altered.tables,altered.tables[0]))
        decision=eligible(plan,altered)
        assert decision == (not any(flags)), flags
        count+=1
        accepted+=decision
    return count,accepted

if __name__ == "__main__":
    negative,positive=controls()
    n,yes=sweep()
    print(f"M06 targeted controls: {negative} rejected, {positive} positive")
    print(f"M06 evidence fault combinations: {n}; {yes} eligible, {n-yes} blocked")
    print("Synthetic expected manifest only; no capture authentication or hardware authority.")
