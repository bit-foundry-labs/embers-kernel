"""DARH v5: bounded host-only composition, with actual v1 interval predicate."""
from collections import deque
from dataclasses import dataclass, replace
from functools import lru_cache

from frame_reference import Dependency, Leaf, Span, P, PHYS, VBASE, make, review

MAX_REVISION = 7
MAX_GENERATION = 2
ROOT = PHYS + 20 * P

@dataclass(frozen=True)
class State:
    target: str
    layout: int = 0
    alias: bool = False
    open: bool = True
    generation: int = 0
    handles: tuple = (-1, -1)  # idle=-1, pending=0..2, active=3..5
    revision: int = 0
    sample: tuple = (-1, False)
    published: int = -1
    late: bool = False

def active(h):
    return h >= 3

def change_handle(s, i, value):
    return tuple(value if j == i else h for j, h in enumerate(s.handles))

@lru_cache(maxsize=None)
def capture(target, layout, alias, opened, active_mask, revision, policy):
    size = 16 if target == "stack" else 107
    def dep(name, va_page, frame, offset, length):
        va = VBASE + va_page * P
        return Dependency(name, Span(va + offset, va + offset + length),
                          (Leaf(va, PHYS + frame * P, P),))
    deps = []
    if layout == 0:
        deps.append(dep("KernelState", 0, 0, 8, 3616))
    if layout < 2:
        deps.append(dep("RSP", 1, 1, P - 8, 8))
    if alias:
        deps.append(dep("alias", 10, 0, P - 1, 1))
    for i in range(2):
        if active_mask & (1 << i) and not (policy == "ignoreSecond" and i == 1):
            deps.append(dep(f"borrower-{i}", 20 + i, 2 + i, 0, 1))
    # Mutant deliberately substitutes a disjoint root; no actual root changes.
    root = PHYS + 128 * P if policy == "omitRoot" else ROOT
    return make((Span(PHYS, PHYS + size * P),), deps, root=root,
                revision=revision + 1, sealed=not opened)

def observed(s, policy):
    mask = sum(1 << i for i, h in enumerate(s.handles) if active(h))
    c = capture(s.target, s.layout, s.alias, s.open, mask, s.revision, policy)
    return review(c, c)

def actual_clear(s):
    # Independent frame-set oracle for this finite layout (not interval code).
    candidate = set(range(16 if s.target == "stack" else 107))
    used = {20}
    if s.layout == 0:
        used.add(0)
    if s.layout < 2:
        used.add(1)
    if s.alias:
        used.add(0)
    used.update(2 + i for i, h in enumerate(s.handles) if active(h))
    return not s.open and not (candidate & used)

def sound(s):
    return (not s.late and
            all(not active(h) or h - 3 == s.generation for h in s.handles) and
            (s.published == -1 or (s.published == s.revision and actual_clear(s))))

def transitions(s, policy):
    def edit(**kw):
        return replace(s, revision=s.revision+1,
                       published=s.published if policy == "noInvalidate" else -1, **kw)
    yield "observe", replace(s, sample=(s.revision, observed(s, policy)))
    if s.published == -1 and s.sample[1] and (policy == "cached" or s.sample[0] == s.revision):
        yield "publish-review", replace(s, published=s.sample[0])
    for i,h in enumerate(s.handles):
        if s.open and h == -1:
            yield f"sample-handle({i})", replace(s, handles=change_handle(s,i,s.generation))
        if 0 <= h < 3:
            yield f"cancel({i})", replace(s, handles=change_handle(s,i,-1))
    if s.revision >= MAX_REVISION:
        return
    if s.layout < 2:
        yield "move-state" if s.layout == 0 else "leave-stack", edit(layout=s.layout+1)
    yield "toggle-alias", edit(alias=not s.alias)
    if s.open:
        yield "close", edit(open=False)
    elif s.generation < MAX_GENERATION and not any(map(active,s.handles)):
        yield "logical-reopen", edit(open=True,generation=s.generation+1)
    for i,h in enumerate(s.handles):
        if active(h):
            yield f"release({i})", edit(handles=change_handle(s,i,-1))
        elif 0 <= h < 3 and (s.open or policy == "lateAdmission"):
            fresh = h % 2 == s.generation % 2 if policy == "wrapped" else h == s.generation
            if fresh:
                yield f"activate({i})", edit(handles=change_handle(s,i,h+3),late=s.late or not s.open)

def explore(policy):
    starts = [State("stack"), State("descriptor")]
    parents = dict.fromkeys(starts)
    queue = deque(starts)
    witnesses = [0,0,0]
    while queue:
        s = queue.popleft()
        if not sound(s):
            trace = []
            while parents[s] is not None:
                s, action = parents[s]
                trace.append(action)
            return len(parents), witnesses, (s.target, list(reversed(trace)))
        if policy == "checked":
            assert observed(s, policy) == actual_clear(s), s
        witnesses[0] += s.published != -1
        witnesses[1] += all(map(active,s.handles))
        witnesses[2] += s.generation == 2 and 0 in s.handles
        for action,nxt in transitions(s,policy):
            if nxt not in parents:
                parents[nxt] = (s,action)
                queue.append(nxt)
    return len(parents), witnesses, None

def main():
    n,w,trace = explore("checked")
    assert trace is None and all(w)
    print(f"Integrated checked: {n} states; review, dual active, ABA exposure witnesses: {w}")
    print(f"CHECKED_STATE_COUNT={n}")
    for policy in ("cached","noInvalidate","omitRoot","ignoreSecond","wrapped","lateAdmission"):
        _,_,trace = explore(policy)
        assert trace is not None,policy
        print(f"{policy}: {trace[0]}: {' -> '.join(trace[1])}")

if __name__ == "__main__":
    main()
