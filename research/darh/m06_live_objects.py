#!/usr/bin/env python3
"""Independent offline ELF coverage reference for #168; no runtime authority.

Existing structural ELF parser and raw-table decoder are reused, not the
collector's role inventory. Only recorded four-level default captures are
supported; no assertion about active exception routing, lifetime or ownership.
"""
import argparse
from bisect import bisect_right
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

from m06_retained_bounds import ADDR, PAGE, RAM, U64, decode, demand, report_leaves

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from check_elf_loads import canonical_48, parse_loads, serial_base
sys.path.pop(0)

REQUIRED = (
    "embers_rust_kernel::boot_memory::BOOT_MAP_STORAGE",
    "embers_rust_kernel::KERNEL_STATE",
    "embers_rust_kernel::arch::GDT",
    "embers_rust_kernel::arch::IDT",
    "embers_rust_kernel::arch::TSS",
    "embers_rust_kernel::arch::DOUBLE_FAULT_STACK",
)


def interval(start, size):
    demand(type(start) is int and type(size) is int and
           0 < size <= RAM and 0 <= start < U64 and start + size <= U64,
           "invalid live interval")
    demand(canonical_48(start) and canonical_48(start + size - 1) and
           start >> 47 == (start + size - 1) >> 47, "noncanonical live interval")
    return start, start + size


def required_ranges(loads, nm_text):
    """Compute from ELF memory size, not file size or reported roles."""
    ranges = {f"LOAD-{i}": (row["vaddr"], row["memsz"])
              for i, row in enumerate(loads)}
    for name in REQUIRED:
        matches = []
        for line in nm_text.splitlines():
            fields = line.split(maxsplit=3)
            if len(fields) == 4 and fields[3] == name:
                demand(fields[2] in ("b", "B", "d", "D", "r", "R"),
                       f"unexpected symbol type: {name}")
                matches.append((int(fields[0], 16), int(fields[1], 16)))
        demand(len(matches) == 1, f"missing/ambiguous symbol: {name}")
        start, end = interval(*matches[0])
        demand(sum(row["vaddr"] <= start and end <= row["vaddr"] + row["memsz"]
                   for row in loads) == 1, f"symbol outside LOAD: {name}")
        ranges[name] = matches[0]
    return ranges


def coverage(ranges, leaves, table_frames, physical_base, virtual_base):
    """Return unique backing pages and per-role byte coverage.

    A decoded leaf may be huge. Split at 4 KiB boundaries without rounding
    the logical object outward when checking overlap. Shared boundary pages
    and containment in a LOAD are valid; count backing frames just once.
    """
    demand(type(physical_base) is int and 0 < physical_base < RAM and
           physical_base % PAGE == 0 and type(virtual_base) is int and
           canonical_48(virtual_base) and virtual_base % PAGE == 0,
           "invalid image base")
    rows = sorted(leaves)
    starts = [row[0] for row in rows]
    demand(all(a[0] + a[2] <= b[0] for a, b in zip(rows, rows[1:])),
           "ambiguous leaf coverage")
    frames = set(table_frames)
    covered = set()
    roles = {}
    for name, (start, size) in ranges.items():
        va, end = interval(start, size)
        demand(va >= virtual_base, f"range below image: {name}")
        pages = set()
        while va < end:
            idx = bisect_right(starts, va) - 1
            demand(idx >= 0 and va < rows[idx][0] + rows[idx][2],
                   f"missing mapping: {name}")
            v, p, length, *_ = rows[idx]
            n = min(end - va, PAGE - va % PAGE, v + length - va)
            pa = p + va - v
            demand(pa == physical_base + va - virtual_base and
                   0 <= pa < RAM and pa + n <= RAM, f"wrong backing: {name}")
            frame = pa & -PAGE
            demand(frame not in frames, f"table overlaps live bytes: {name}")
            pages.add(frame)
            va += n
        roles[name] = len(pages)
        covered.update(pages)
    return roles, covered


def elf_ranges(elf):
    loads = parse_loads(elf)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "kernel.elf"
        path.write_bytes(elf)
        symbols = subprocess.check_output(["nm", "-n", "-S", "-C", path], text=True)
    return required_ranges(loads, symbols)


def audit_archive(path, archive_sha, elf_sha):
    raw = path.read_bytes()
    demand(hashlib.sha256(raw).hexdigest() == archive_sha, "archive digest mismatch")
    prefix = "m06-inherited-capture/"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = archive.namelist()
        demand(len(set(names)) == len(names), "duplicate archive path")
        elf = archive.read(prefix + "kernel.elf")
        demand(hashlib.sha256(elf).hexdigest() == elf_sha, "ELF digest mismatch")
        image = json.loads(archive.read(prefix + "image.json"))
        demand(image["elf_sha256"] == elf_sha and image["feature"] == "default" and
               image["ram"] == RAM, "image metadata mismatch")
        ranges = elf_ranges(elf)
        for launch in ("launch-a", "launch-b"):
            base = prefix + launch + "/"
            report = json.loads(archive.read(base + "inventory.json"))
            regs = archive.read(base + "registers.txt").decode("ascii")
            serial = archive.read(base + "serial.bin")
            demand(hashlib.sha256(serial).hexdigest() == report["serial_sha256"],
                   "serial digest mismatch")
            def reg(name):
                match = re.findall(r"\b" + name + r"=([0-9a-fA-F]+)\b", regs)
                demand(len(match) == 1, f"missing/ambiguous register {name}")
                return int(match[0], 16)
            demand(reg("CR3") == report["cr3"] and reg("CR4") & (1 << 12) == 0,
                   "root mismatch or unsupported LA57")
            tables = {}
            for name in names:
                if name.startswith(base + "tables/") and name.endswith(".bin"):
                    stem = name[len(base + "tables/"):]
                    demand(re.fullmatch(r"[0-9a-f]{16}\.bin", stem), "invalid table name")
                    tables[int(stem[:-4], 16)] = archive.read(name)
            leaves = decode(tables, reg("CR3") & ADDR, report["physical_bits"],
                            bool(reg("EFER") & (1 << 11)))
            demand(leaves == report_leaves(report) and len(tables) == report["tables"],
                   "recorded/raw leaf mismatch")
            physical = serial_base(serial.decode("ascii"), "physical")
            virtual = serial_base(serial.decode("ascii"), "virtual")
            demand((physical, virtual) == (report["physical_base"], report["virtual_base"]),
                   "reported image base mismatch")
            counts, pages = coverage(ranges, leaves, tables, physical, virtual)
            omitted = sorted(set(ranges) - set(report["roles"]))
            print(json.dumps(dict(launch=launch, roles=counts, unique_pages=len(pages),
                                  absent_report_roles=omitted), sort_keys=True))


def self_test():
    v, p = 0xffffffff80000000, 0x100000
    # Memory size extends beyond the two file bytes across three pages.
    loads = [dict(vaddr=v, filesz=2, memsz=3 * PAGE - 1)]
    symbols = "\n".join(f"{v+i*16:x} 10 b {name}" for i, name in enumerate(REQUIRED))
    ranges = required_ranges(loads, symbols)
    demand(ranges["LOAD-0"] == (v, 3 * PAGE - 1), "lost zero-fill tail")
    leaves = [(v + i*PAGE, p + i*PAGE, PAGE) for i in range(3)]
    counts, pages = coverage(ranges, leaves, [], p, v)
    demand(len(pages) == 3 and counts["LOAD-0"] == 3 and
           all(counts[name] == 1 for name in REQUIRED), "shared coverage count")
    # 16 KiB at offset 112 covers five pages, with two adjacent objects
    # sharing a boundary rather than being counted twice.
    five = [(v+i*PAGE, p+i*PAGE, PAGE) for i in range(5)]
    counts, pages = coverage({"stack": (v+112, 4*PAGE), "next": (v+112+4*PAGE, 16)},
                             five, [], p, v)
    demand(counts == {"stack": 5, "next": 1} and len(pages) == 5, "boundary coverage")
    counts, pages = coverage({"huge": (v+112, 4*PAGE)}, [(v,2*p,2 << 20)], [], 2*p, v)
    demand(len(pages) == 5, "large leaf coverage")

    cases = [
        (lambda: coverage(ranges, leaves[:-1], [], p, v), "missing mapping: LOAD-0"),
        (lambda: coverage(ranges, leaves[:1]+leaves[2:], [], p, v), "missing mapping: LOAD-0"),
        (lambda: coverage(ranges, leaves, [p+PAGE], p, v), "table overlaps live bytes: LOAD-0"),
        (lambda: coverage(ranges, [(v,p+PAGE,PAGE)]+leaves[1:], [], p, v), "wrong backing: LOAD-0"),
        (lambda: coverage(ranges, leaves+[leaves[0]], [], p, v), "ambiguous leaf coverage"),
        (lambda: required_ranges(loads, symbols.split("\n",1)[1]), f"missing/ambiguous symbol: {REQUIRED[0]}"),
        (lambda: required_ranges(loads, symbols+"\n"+symbols.splitlines()[0]), f"missing/ambiguous symbol: {REQUIRED[0]}"),
        (lambda: interval(U64-1, 2), "invalid live interval"),
        (lambda: interval((1<<47)-1, 2), "noncanonical live interval"),
    ]
    for run, expected in cases:
        try:
            run()
        except ValueError as exc:
            demand(str(exc) == expected, f"wrong rejection: {exc}")
        else:
            raise AssertionError(f"accepted negative control: {expected}")
    print(f"Live-object coverage: 3 positive, {len(cases)} rejected (host fixtures only)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--elf-sha256")
    args = parser.parse_args()
    if args.self_test and not args.archive:
        self_test()
    elif args.archive and args.archive_sha256 and args.elf_sha256 and not args.self_test:
        audit_archive(args.archive, args.archive_sha256, args.elf_sha256)
    else:
        parser.error("use --self-test or --archive with both independently recorded digests")


if __name__ == "__main__":
    main()
