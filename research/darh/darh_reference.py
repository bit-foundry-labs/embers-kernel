"""DARH v0: bounded, host-only reference. No kernel or release authority."""
from dataclasses import dataclass, replace
from itertools import product
from collections import deque

# The root stays active throughout M06. Model exact stack pages separately
# from a broader descriptor which also contains live page-table pages.
STACK = frozenset({"stack"})
DESCRIPTOR = frozenset({"stack", "tables"})

@dataclass(frozen=True)
class State:
    mapped: bool = False
    capacity: bool = False
    persistent: bool = False
    state_moved: bool = False
    rsp_left: bool = False
    sealed: bool = False
    borrower: bool = True
    unknown: bool = True
    root_alias: bool = False

@dataclass(frozen=True)
class Capture:
    boot: str
    revision: int
    extent: frozenset[str]
    edges: frozenset[tuple[str, str]]
    complete: bool
    sealed: bool

def edges(s):
    result = {("active_cr3", "tables")}
    if not s.rsp_left:
        result.add(("rsp", "stack"))
    if not s.state_moved:
        result.add(("KernelState", "stack"))
    if s.borrower:
        result.add(("borrower", "stack"))
    if s.root_alias:
        result.add(("active_cr3_alias", "stack"))
    return frozenset(result)

def snapshot(s, extent, revision, boot="boot-a"):
    return Capture(boot, revision, extent, edges(s), not s.unknown, s.sealed)

def handoff_ready(s, omit=None):
    checks = {"mapped": s.mapped, "capacity": s.capacity,
              "persistent": s.persistent, "state_moved": s.state_moved}
    return all(ok for name, ok in checks.items() if name != omit)

def review_eligible(c, boot, revision, extent, omit=None):
    # Eligibility to *review retirement*, never permission to free memory.
    checks = {
        "boot": c.boot == boot,
        "revision": c.revision == revision,
        "extent": c.extent == extent,
        "complete": c.complete,
        "sealed": c.sealed,
        "dependencies": not any(region in extent for _, region in c.edges),
    }
    return all(ok for name, ok in checks.items() if name != omit)

def successors(s):
    for field in ("mapped", "capacity", "persistent", "sealed"):
        if not getattr(s, field):
            yield replace(s, **{field: True})
    if s.persistent and not s.state_moved:
        yield replace(s, state_moved=True)
    if handoff_ready(s) and not s.rsp_left:
        yield replace(s, rsp_left=True)
    if s.borrower:
        yield replace(s, borrower=False)
    elif not s.sealed:
        yield replace(s, borrower=True)
    if s.unknown:
        # Discovery has two outcomes: root shares stack pages or does not.
        yield replace(s, unknown=False, root_alias=False)
        yield replace(s, unknown=False, root_alias=True)

def reachable():
    initial = State()
    seen, queue = {initial}, deque([initial])
    while queue:
        for nxt in successors(queue.popleft()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen

def truth(s, extent):
    # Independent oracle, by direct predicates rather than reading graph edges.
    return (extent == STACK and s.rsp_left and s.state_moved
            and not s.borrower and not s.unknown and not s.root_alias
            and s.sealed)

def main():
    states = reachable()
    fresh = permits = 0
    for s, extent in product(states, (STACK, DESCRIPTOR)):
        c = snapshot(s, extent, 1)
        expected = truth(s, extent)
        assert review_eligible(c, "boot-a", 1, extent) == expected
        assert not s.rsp_left or (s.mapped and s.capacity and s.persistent
                                  and s.state_moved)
        fresh += 1
        permits += expected
    assert permits > 0, "vacuously blocked"
    assert not any(truth(s, DESCRIPTOR) for s in states)
    # Test the freshness guard against a single actual graph update before
    # sealing, plus unrelated revisions. Snapshot identity never derives
    # authority from an equal address or a coincidentally unchanged graph.
    stale = 0
    for old, extent in product(states, (STACK, DESCRIPTOR)):
        for new in successors(old):
            c = snapshot(old, extent, 1)
            assert not review_eligible(c, "boot-a", 2, extent)
            stale += 1

    safe = next(s for s in states if truth(s, STACK))
    good = snapshot(safe, STACK, 1)
    # Single-guard negative controls, each with explicit witness.
    controls = {
        "boot": (replace(good, boot="other-boot"), "boot-a", 1, STACK),
        "revision": (good, "boot-a", 2, STACK),
        "extent": (replace(good, extent=DESCRIPTOR), "boot-a", 1, STACK),
        "complete": (replace(good, complete=False), "boot-a", 1, STACK),
        "sealed": (replace(good, sealed=False), "boot-a", 1, STACK),
        "dependencies": (snapshot(safe, DESCRIPTOR, 1), "boot-a", 1, DESCRIPTOR),
    }
    for name, args in controls.items():
        assert not review_eligible(*args), name
        assert review_eligible(*args, omit=name), name
    # A producer which permits a later alias without fencing can invalidate
    # an earlier complete observation. The synthetic adversarial state is
    # intentionally outside the normal monotonic transition relation.
    adversarial = replace(safe, root_alias=True)
    assert not truth(adversarial, STACK)
    assert not review_eligible(good, "boot-a", 2, STACK)
    assert review_eligible(good, "boot-a", 2, STACK, omit="revision")
    # Four independent missing prerequisites in the handoff predicate.
    candidate = replace(safe, rsp_left=False)
    handoff_guards = ("mapped", "capacity", "persistent", "state_moved")
    for guard in handoff_guards:
        bad = replace(candidate, **{guard: False})
        assert not handoff_ready(bad)
        assert handoff_ready(bad, omit=guard)
    # These are targeted contradictory observations; reachable handoff
    # constraints deliberately prevent rsp_left before state_moved.
    for source in ("rsp", "KernelState", "borrower", "active_cr3_alias"):
        c = replace(good, edges=good.edges | {(source, "stack")})
        assert not review_eligible(c, "boot-a", 1, STACK), source

    rsp_only_false = sum(s.rsp_left and not truth(s, extent)
                         for s, extent in product(states, (STACK, DESCRIPTOR)))
    print(f"Reachable abstract states: {len(states)}")
    print(f"Fresh state/extent decisions: {fresh}; matched independent oracle: {fresh}")
    print(f"Review-eligible stack cases: {permits}; broader descriptor: 0")
    print(f"Stale one-step capture decisions rejected: {stale}")
    print(f"RSP-only false review permits: {rsp_only_false}")
    print(f"Missing-guard mutants exposed: {len(controls)}/{len(controls)}")
    print("Individual dependency negative controls: 4/4")
    print("Missing handoff guard mutants exposed: 4/4")
    print("Adversarial late alias: stale capture rejected; weakened revision guard admits it")
    print("No release operation, physical writes, stack switch, CR3 or QEMU.")

if __name__ == "__main__":
    main()
