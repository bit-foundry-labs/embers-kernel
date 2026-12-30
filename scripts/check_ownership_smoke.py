#!/usr/bin/env python3
"""Independent numeric check of the feature-only M05 ledger and retained M06 registry.

The guest reports actual fields, but this is not a raw-memory read, complete
owner inventory, authenticated capture, or physical mapping authority.
"""
import argparse
from pathlib import Path
import re

PAGE = 4096
U64_MAX = (1 << 64) - 1
PREFIX = "OWNER-EVIDENCE:"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def hex64(number):
    return f"0x{number:016x}"


def unique_field(lines, label):
    matches = [line for line in lines if line.startswith(label)]
    require(len(matches) == 1, f"missing or duplicate {label}")
    match = re.fullmatch(re.escape(label) + r"0x([0-9a-f]{16})", matches[0])
    require(match is not None, f"malformed {label}")
    return int(match[1], 16)


def expected_rows(first, before):
    rows = []
    for index in range(8):
        status, generation, owner = (
            ("quarantined", 1, 0) if index == 0 else
            ("owned", 1, 2) if index == 1 else ("available", 0, 0)
        )
        rows.append(
            f"{PREFIX} ledger slot {hex64(index)} frame={hex64(first + (2 + index) * PAGE)} "
            f"generation={hex64(generation)} state={status} owner={hex64(owner)}"
        )
    rows.append(
        f"{PREFIX} registry slot {hex64(0)} start={hex64(first)} "
        f"pages={hex64(2)} owner={hex64(1)}"
    )
    # All temporary slot frames belong to this one retained backing range.
    # The backing label is not the active owner of any individual slot.
    rows.append(
        f"{PREFIX} registry slot {hex64(1)} start={hex64(first + 2 * PAGE)} "
        f"pages={hex64(8)} owner={hex64(3)}"
    )
    for index in range(2, 16):
        rows.append(f"{PREFIX} registry slot {hex64(index)} empty")
    rows.append(f"{PREFIX} retained remaining={hex64(before - 8)}")
    return rows


def check(serial):
    lines = serial.splitlines()
    require(not any("ERROR:" in line for line in lines), "guest reported error")
    first = unique_field(lines, "MEMORY: frame claim 1 = ")
    second = unique_field(lines, "MEMORY: frame claim 2 = ")
    before = unique_field(lines, "MEMORY: remaining pages in selected span = ")
    service = unique_field(lines, "OWNERSHIP: owner 2 frame = ")
    require(first >= 0x100000 and first % PAGE == 0 and second == first + PAGE,
            "initial claims invalid")
    require(8 <= before <= (U64_MAX - first) // PAGE - 2, "invalid original extent")
    require(service == first + 3 * PAGE, "owner 2 disagrees with expected slot")
    evidence = [line for line in lines if line.startswith(PREFIX)]
    # Exact ordered census: no omitted, duplicated, malformed, or extra slots.
    require(evidence == expected_rows(first, before), "ledger/registry census mismatch")
    retained = "MEMORY: boot reservation retained after initialization"
    ready = "READY: Embers Rust no_std entry reached."
    require(lines.count(retained) == lines.count(ready) == 1, "missing or duplicated boot marker")
    # The scalar claims precede the temporary ledger census in the guest.
    # Check their order as well as the transition to the retained registry.
    anchors = (
        f"MEMORY: frame claim 1 = {hex64(first)}",
        f"MEMORY: frame claim 2 = {hex64(second)}",
        f"MEMORY: remaining pages in selected span = {hex64(before)}",
        f"OWNERSHIP: owner 2 frame = {hex64(service)}",
        evidence[0], evidence[7], retained, evidence[8], evidence[-1], ready,
    )
    positions = [lines.index(anchor) for anchor in anchors]
    require(all(left < right for left, right in zip(positions, positions[1:])),
            "wrong observation phase")
    return 2, 8, before - 8


def report(first, before):
    return [
        f"MEMORY: frame claim 1 = {hex64(first)}",
        f"MEMORY: frame claim 2 = {hex64(first + PAGE)}",
        f"MEMORY: remaining pages in selected span = {hex64(before)}",
        f"OWNERSHIP: owner 2 frame = {hex64(first + 3 * PAGE)}",
        *expected_rows(first, before)[:8],
        "MEMORY: boot reservation retained after initialization",
        *expected_rows(first, before)[8:],
        "READY: Embers Rust no_std entry reached.",
    ]


def fixture():
    # A manually specified positive report, independent of expected_rows().
    return [
        "MEMORY: frame claim 1 = 0x0000000000100000",
        "MEMORY: frame claim 2 = 0x0000000000101000",
        "MEMORY: remaining pages in selected span = 0x000000000000001e",
        "OWNERSHIP: owner 2 frame = 0x0000000000103000",
        f"{PREFIX} ledger slot {hex64(0)} frame=0x0000000000102000 generation={hex64(1)} state=quarantined owner={hex64(0)}",
        f"{PREFIX} ledger slot {hex64(1)} frame=0x0000000000103000 generation={hex64(1)} state=owned owner={hex64(2)}",
        *[f"{PREFIX} ledger slot {hex64(i)} frame={address} generation={hex64(0)} state=available owner={hex64(0)}"
          for i, address in enumerate(("0x0000000000104000", "0x0000000000105000",
                                       "0x0000000000106000", "0x0000000000107000",
                                       "0x0000000000108000", "0x0000000000109000"), 2)],
        "MEMORY: boot reservation retained after initialization",
        f"{PREFIX} registry slot {hex64(0)} start=0x0000000000100000 pages={hex64(2)} owner={hex64(1)}",
        f"{PREFIX} registry slot {hex64(1)} start=0x0000000000102000 pages={hex64(8)} owner={hex64(3)}",
        *[f"{PREFIX} registry slot {hex64(i)} empty" for i in range(2, 16)],
        f"{PREFIX} retained remaining=0x0000000000000016",
        "READY: Embers Rust no_std entry reached.",
    ]


def self_test():
    lines = fixture()
    require(check("\n".join(lines)) == (2, 8, 22), "bad positive")
    exhausted = lines.copy()
    exhausted[2] = "MEMORY: remaining pages in selected span = 0x0000000000000008"
    exhausted[-2] = f"{PREFIX} retained remaining=0x0000000000000000"
    require(check("\n".join(exhausted)) == (2, 8, 0), "zero tail rejected")
    # Explicit edits to the synthetic guest report, one fault at a time.
    def replaced(index, old, new):
        require(old in lines[index], "mutation not applied")
        return lines[:index] + [lines[index].replace(old, new, 1)] + lines[index + 1:]

    max_before = (U64_MAX - 0x100000) // PAGE - 2
    cases = [
        lines[:4] + lines[5:],  # missing first ledger slot
        lines[:5] + [lines[4]] + lines[5:],  # duplicate
        lines[:4] + [lines[5], lines[4]] + lines[6:],  # reorder
        replaced(4, "quarantined", "available"),
        replaced(5, "owner=0x0000000000000002", "owner=0x0000000000000001"),
        replaced(5, "generation=0x0000000000000001", "generation=0x0000000000000000"),
        replaced(6, "frame=0x0000000000104000", "frame=0x0000000000103000"),
        replaced(13, "pages=0x0000000000000002", "pages=0x000000000000000a"),
        replaced(14, " start=0x0000000000102000 pages=0x0000000000000008 owner=0x0000000000000003", " empty"),
        replaced(14, "owner=0x0000000000000003", "owner=0x0000000000000002"),
        replaced(14, "pages=0x0000000000000008", "pages=0x0000000000000007"),
        replaced(14, "start=0x0000000000102000", "start=0x0000000000101000"),
        replaced(15, " empty", " start=0x000000000010a000 pages=0x0000000000000001 owner=0x0000000000000004"),
        replaced(len(lines) - 2, "0x0000000000000016", "0x000000000000001e"),
        replaced(3, "0x0000000000103000", "0x0000000000102000"),
        replaced(2, "0x000000000000001e", "0x0000000000000007"),
        replaced(1, "0x0000000000101000", "0x0000000000100000"),
        lines[:-1],
        lines[:12] + lines[13:14] + lines[12:13] + lines[14:],  # wrong census phase
        lines + [f"{PREFIX} unexplained record"],
        lines[:3] + lines[4:] + lines[3:4],  # owner report after READY
        [lines[1], lines[0]] + lines[2:],  # reversed initial claims
        [lines[2]] + lines[:2] + lines[3:],  # remainder before claims
        lines[:3] + lines[4:5] + lines[3:4] + lines[5:],  # owner report inside census
        lines[:2] + lines[3:4] + lines[2:3] + lines[4:],  # owner before remaining count
        lines[:-1] + ["ERROR: simulated boot allocation failure", lines[-1]],
        report(0x000ff000, 0x1e),  # Consistent addresses below 1 MiB.
        report(0x00100001, 0x1e),  # Consistent unaligned base frame.
        report(0x00100000, max_before + 1),  # Extent exceeds the u64 limit.
        lines[:13] + [lines[12]] + lines[13:],  # Duplicated retained marker.
        lines + [lines[-1]],  # Duplicated ready marker.
        [lines[0]] + lines,  # Duplicated scalar claim.
    ]
    for case in cases:
        try:
            check("\n".join(case))
        except ValueError:
            continue
        raise AssertionError("negative control accepted")
    print(f"PASS: {len(cases)} rejected census mutations; 2 positive controls")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial", type=Path, nargs="?")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    if args.serial:
        boot, smoke, remaining = check(args.serial.read_text())
        print(f"PASS: {boot + smoke} persistent registered pages "
              f"({boot} boot + {smoke} smoke backing); {remaining} remaining numeric pages")
        print("Smoke backing is retained; per-slot state is temporary, no physical authority.")
    if not args.self_test and not args.serial:
        parser.error("serial log or --self-test required")


if __name__ == "__main__":
    main()
