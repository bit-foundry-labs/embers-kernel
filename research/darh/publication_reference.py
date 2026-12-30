"""Independent bounded state search of the review-token protocol."""
from collections import deque
from dataclasses import dataclass, replace

MAX_REVISION = 7

@dataclass(frozen=True)
class State:
    target: str
    moved: bool = False
    rsp: bool = False
    sealed: bool = False
    borrower: bool = True
    alias: bool = False
    revision: int = 0
    sampled: int = -1
    sample_clear: bool = False
    sample_sealed: bool = False
    published: int = -1
    invalidated: bool = False

def clear(s):
    return s.target == "stack" and s.moved and s.rsp and not s.borrower and not s.alias

def sound(s):
    return s.published == -1 or (s.published == s.revision and s.sealed and clear(s))

def transitions(s, policy):
    if s.revision < MAX_REVISION:
        changes = []
        if not s.moved:
            changes.append(("move-state", {"moved": True}))
        if s.moved and not s.rsp:
            changes.append(("leave-stack", {"rsp": True}))
        if not s.sealed:
            changes.append(("seal", {"sealed": True}))
        if s.borrower:
            changes.append(("drain", {"borrower": False}))
        if not s.borrower and not s.sealed:
            changes.append(("borrow", {"borrower": True}))
        changes.append(("toggle-alias", {"alias": not s.alias}))
        for label, change in changes:
            keep = policy == "noInvalidate"
            yield label, replace(s, **change, revision=s.revision+1,
                published=s.published if keep else -1,
                invalidated=s.invalidated or (s.published != -1 and not keep))
    observed = (s.moved and s.rsp and not s.borrower and not s.alias
                and (s.target == "stack" or policy == "omitRoot"))
    yield "observe", replace(s, sampled=s.revision, sample_clear=observed, sample_sealed=s.sealed)
    if (s.published == -1 and s.sampled != -1 and s.sample_clear and s.sample_sealed
            and (policy == "cached" or s.sampled == s.revision)):
        yield "publish", replace(s, published=s.sampled)

def explore(policy):
    initial = [State("stack"), State("descriptor")]
    queue = deque(initial)
    parent = {s: None for s in initial}
    pub = invalid = 0
    while queue:
        s = queue.popleft()
        if not sound(s):
            trace = []
            cursor = s
            while parent[cursor] is not None:
                previous, label = parent[cursor]
                trace.append(label)
                cursor = previous
            return len(parent), pub, invalid, (cursor.target, list(reversed(trace)))
        pub += s.published != -1
        invalid += s.invalidated
        for label, nxt in transitions(s, policy):
            if nxt not in parent:
                parent[nxt] = (s, label)
                queue.append(nxt)
    return len(parent), pub, invalid, None

def main():
    n,p,i,c = explore("checked")
    assert c is None and p and i
    print(f"Checked: {n} distinct states, {p} live review states, {i} invalidation witness states")
    print(f"CHECKED_STATE_COUNT={n}")
    for fault in ("cached","noInvalidate","omitRoot"):
        _,_,_,trace = explore(fault)
        assert trace is not None, fault
        print(f"{fault}: {trace[0]}: {' -> '.join(trace[1])}")
if __name__ == "__main__":
    main()
