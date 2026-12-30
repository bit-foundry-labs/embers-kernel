"""Independent exhaustive search of a bounded logical borrower protocol."""
from collections import deque
from dataclasses import dataclass, replace

MAX_GENERATION = 2
BORROWERS = 2

@dataclass(frozen=True)
class State:
    phase: str = "open"
    generation: int = 0
    handles: tuple = (("idle", -1), ("idle", -1))


def transitions(s, policy):
    def update(i, mode, stamp):
        return replace(s, handles=tuple((mode, stamp) if j == i else h
                                         for j, h in enumerate(s.handles)))

    for i, (mode, stamp) in enumerate(s.handles):
        if mode == "idle" and s.phase == "open":
            yield f"sample({i})", update(i, "pending", s.generation)
        if mode == "pending":
            yield f"cancel({i})", update(i, "idle", -1)
            fresh = (stamp % 2 == s.generation % 2 if policy == "wrapped"
                     else stamp == s.generation)
            if fresh and (s.phase == "open" or policy == "lateAdmission"):
                yield f"activate({i})", update(i, "active", stamp)
        if mode == "active":
            yield f"release({i})", update(i, "idle", -1)
    if s.phase == "open":
        yield "close", replace(s, phase="closed")
    active = [mode == "active" for mode, _ in s.handles]
    drained = not (active[0] if policy == "ignoreSecond" else any(active))
    if s.phase == "closed" and drained:
        yield "publish-review", replace(s, phase="review")
    if s.phase == "review" and s.generation < MAX_GENERATION:
        yield "logical-reopen", replace(s, phase="open", generation=s.generation+1)


def safe(s):
    return (all(mode != "active" or stamp == s.generation for mode, stamp in s.handles)
            and (s.phase != "review" or all(mode != "active" for mode, _ in s.handles)))


def witnesses(s):
    return (s.phase == "review", all(mode == "active" for mode, _ in s.handles),
            s.generation == 2 and any(mode == "pending" and stamp == 0 for mode, stamp in s.handles))


def explore(policy):
    initial = State()
    queue = deque([initial])
    parents = {initial: None}
    counts = [0, 0, 0]
    while queue:
        s = queue.popleft()
        if not safe(s):
            trace = []
            while parents[s] is not None:
                s, action = parents[s]
                trace.append(action)
            return len(parents), counts, list(reversed(trace))
        counts = [n + int(w) for n, w in zip(counts, witnesses(s))]
        for action, nxt in transitions(s, policy):
            if nxt not in parents:
                parents[nxt] = (s, action)
                queue.append(nxt)
    return len(parents), counts, None


def main():
    n, counts, trace = explore("checked")
    assert trace is None and all(counts)
    print(f"Checked concurrent: {n} states; review, dual-active, ABA exposure witnesses: {counts}")
    print(f"CHECKED_STATE_COUNT={n}")
    for policy in ("wrapped", "lateAdmission", "ignoreSecond"):
        _, _, trace = explore(policy)
        assert trace is not None, policy
        print(f"{policy}: {' -> '.join(trace)}")


if __name__ == "__main__":
    main()
