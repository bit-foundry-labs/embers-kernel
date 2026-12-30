#!/usr/bin/env python3
"""Synthetic M06 comparison under a trusted host's single-boot assumption."""
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path
import sys
from uuid import UUID

from m06_ghost_ownership import PAGE, compare, require

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    import check_ownership_smoke as census
finally:
    sys.path.pop(0)


@dataclass(frozen=True)
class Launch:
    """The host assigns the VM identity and tracks resets independently."""

    vm: UUID
    boot: int


@dataclass(frozen=True)
class Observation:
    origin: Launch
    kind: str
    payload: tuple


def known(origin):
    return (type(origin) is Launch and type(origin.vm) is UUID and origin.vm.int != 0
            and type(origin.boot) is int and origin.boot > 0)


def reconcile(expected, observations):
    """Return boot, backing and remaining page counts for this synthetic layout."""
    require(known(expected), "unknown expected launch")
    observations = tuple(observations)
    kinds = ("map", "initial", "ledger", "retained", "protected")
    require(tuple(row.kind for row in observations) == kinds, "observation sequence")
    for row in observations:
        require(known(row.origin) and row.origin == expected, "launch mismatch")

    regions, initial, ledger, retained, protected = (row.payload for row in observations)
    pool, scalars = initial
    require(len(regions) == 1 and len(regions[0]) == 3
            and type(regions[0][2]) is int, "map inventory")
    require(all(type(n) is int for n in pool), "pool fields")
    require(tuple((name, size) for name, _, size in protected) == (
        ("conditional stack minimum", 65536), ("table", PAGE), ("LOAD-0", PAGE)
    ), "protected inventory")
    require((len(scalars), len(ledger), len(retained)) == (4, 8, 19), "phase lengths")
    lines = scalars + ledger + retained
    require(all(line.splitlines() == [line] for line in lines), "invalid line")

    # Use the very same initial claims for both comparisons.
    claims = tuple(census.unique_field(scalars, f"MEMORY: frame claim {i} = ")
                   for i in (1, 2))
    before = census.unique_field(scalars, "MEMORY: remaining pages in selected span = ")
    pages = compare(regions, pool, claims, before, protected)
    boot, backing, after = census.check("\n".join(lines))
    # The temporary slots partition the backing. Only the backing persists.
    require(boot + backing + after == pages, "retained conservation")
    return boot, backing, after


def fixture(origin):
    """Split the repository's hand-specified 32-page report at the two phases."""
    lines = tuple(census.fixture())
    return (
        Observation(origin, "map", ((0x100000, 0x20000, 0),)),
        Observation(origin, "initial", ((0x100000, 0x120000, 32), lines[:4])),
        Observation(origin, "ledger", lines[4:12]),
        Observation(origin, "retained", lines[12:]),
        Observation(origin, "protected", (
            ("conditional stack minimum", 0x200000, 65536),
            ("table", 0x120000, 4096), ("LOAD-0", 0x300000, 4096),
        )),
    )


def reject(expected, rows, reason):
    try:
        reconcile(expected, rows)
    except ValueError as error:
        if str(error) == reason:
            return
        raise
    raise AssertionError(f"accepted negative control for {reason}")


def self_test():
    a = Launch(UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"), 1)
    b = Launch(UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"), 1)
    left, right = fixture(a), fixture(b)
    for expected, rows in ((a, left), (b, right)):
        require(reconcile(expected, rows) == (2, 8, 22), "matched capture")
    # Fix A in advance. Try every nonempty substitution, including just the
    # ledger and the entire bundle, from another VM and a later boot of A.
    for origin, label in ((b, "another VM"), (Launch(a.vm, 2), "a later boot")):
        foreign = fixture(origin)
        require(all(x.payload == y.payload for x, y in zip(left, foreign)), "payload drift")
        rejected = 0
        for choices in product((False, True), repeat=len(left)):
            if any(choices):
                rows = tuple(other if swap else original
                             for original, other, swap in zip(left, foreign, choices))
                reject(a, rows, "launch mismatch")
                rejected += 1
        print(f"Rejected {rejected} synthetic substitutions from {label}.")

    for anchor in (None, (a, b), Launch(UUID(int=0), 1), Launch(a.vm, 0)):
        reject(anchor, left, "unknown expected launch")
    reject(Launch(a.vm, 2), left, "launch mismatch")
    reject(a, fixture(None), "launch mismatch")
    for i, row in enumerate(left):
        reject(a, left[:i] + left[i + 1:], "observation sequence")
        reject(a, left[:i] + (row,) + left[i:], "observation sequence")

    regions, initial, ledger, retained, protected = left
    reject(a, (regions, initial, retained, ledger, protected), "observation sequence")
    reject(a, left[:4] + (replace(protected, payload=protected.payload[:2]),),
           "protected inventory")
    tail = protected.payload[:2] + (("LOAD-0", 0x11f000, PAGE),)
    reject(a, left[:4] + (replace(protected, payload=tail),),
           "numeric pool intersects observed LOAD-0")

    # A valid census from a 33-page pool contradicts the independent 32-page map.
    larger = tuple(census.report(0x100000, 31))
    require(census.check("\n".join(larger)) == (2, 8, 23), "larger census")
    different = (regions, replace(initial, payload=(initial.payload[0], larger[:4])),
                 ledger, replace(retained, payload=larger[12:]), protected)
    reject(a, different, "claim conservation")
    duplicate = ledger.payload[:1] + ledger.payload[:1] + ledger.payload[2:]
    reject(a, left[:2] + (replace(ledger, payload=duplicate),) + left[3:],
           "ledger/registry census mismatch")
    charged_twice = retained.payload[:-2] + (
        "OWNER-EVIDENCE: retained remaining=0x000000000000000e", retained.payload[-1])
    reject(a, left[:3] + (replace(retained, payload=charged_twice), protected),
           "ledger/registry census mismatch")
    print("Synthetic A and B matched. All controls passed. 2 + 8 + 22 = 32 pages.")


if __name__ == "__main__":
    self_test()
