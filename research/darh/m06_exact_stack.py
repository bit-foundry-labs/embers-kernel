#!/usr/bin/env python3
"""Offline #170 task 05 reference for a pinned post-#155 default build.

Only archived observations and synthetic descriptor words; no guest access.
The minimum stack window is conditional, not peak usage or a lifetime proof.
"""
import argparse
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zipfile

from m06_rsp_cfg import Image, walk
from m06_retained_bounds import (
    ADDR, PAGE, RAM, U64, by_va, decode, demand, map_kind, overlap,
    report_leaves, sha, single,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from check_elf_loads import canonical_48, parse_loads, serial_base
sys.path.pop(0)

ARCHIVE = "2c84dd38352b21d30d94fc4b06abb0b82441c474affcc7bc5c16e18569634390"
ELF = "726cda50805e42a77f7676df02f52091be8f4041f58fdcf1ff0434e411c6bd69"
HEAD = "aee3ac4e2e66116465d343eb6bc84b6abf5d8de5"
PREFIX = "m06-inherited-capture/"
PROLOGUE_DEPTH = 4 * 8 + 0x458
MINIMUM = 64 * 1024


def exact_binary(elf):
    demand(sha(elf) == ELF, "ELF digest mismatch")
    loads = parse_loads(elf)
    demand(struct.unpack_from("<Q", elf, 24)[0] == 0xffffffff80000330,
           "entry mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "kernel.elf"
        path.write_bytes(elf)
        asm = subprocess.check_output(["objdump", "-d", "-C", "-M", "intel",
                                       "--no-show-raw-insn", path], text=True)
        nm = subprocess.check_output(["nm", "-n", "-S", "-C", path], text=True)
    instructions = {int(a, 16): " ".join(i.split()) for a, i in
                    re.findall(r"^([0-9a-f]+):\s+(.+)$", asm, re.M)}
    expected = {
        0xffffffff80000330: "push r15", 0xffffffff80000332: "push r14",
        0xffffffff80000334: "push r12", 0xffffffff80000336: "push rbx",
        0xffffffff80000337: "sub rsp,0x458",
        0xffffffff800009d3: "mov r15,rsp",
        0xffffffff80000d3c: "call ffffffff80000d50 <embers_rust_kernel::run_kernel>",
        0xffffffff80000dc2: "cli", 0xffffffff80000dd0: "hlt",
        0xffffffff80000dd1: "jmp ffffffff80000dd0 <embers_rust_kernel::run_kernel+0x80>",
    }
    demand(all(instructions.get(a) == v for a, v in expected.items()),
           "reviewed instruction mismatch")
    df = int(single(r"^([0-9a-f]+) [tT] embers_df_stub$", nm), 16)
    stack = single(r"^([0-9a-f]+) ([0-9a-f]+) [bB] embers_rust_kernel::arch::DOUBLE_FAULT_STACK$", nm)
    ist, size = (int(x, 16) for x in stack)
    rx, rw = loads[0], loads[2]
    demand(rx["vaddr"] <= df < rx["vaddr"] + rx["filesz"],
           "DF entry outside file-backed RX")
    demand(size == 4 * PAGE and ist % 16 == 0 and
           rw["vaddr"] <= ist < ist + size <= rw["vaddr"] + rw["memsz"],
           "invalid ELF IST1 extent")
    return df, ist, size


def modeled_fault_depth(normal_depth, software_extra, error_code, alignment_slack):
    """Separate hypothetical single-fault frame arithmetic from observation."""
    demand(type(error_code) is bool and 0 <= alignment_slack <= 15 and
           normal_depth >= 0 and software_extra >= 0, "invalid fault model input")
    # Intel SDM Vol. 3A, interrupt stack frame in 64-bit mode:
    # five eight-byte slots, plus an error code
    # for the modeled GP/PF/DF path. Alignment may consume up to 15 bytes.
    return normal_depth + alignment_slack + 5 * 8 + 8 * error_code + software_extra


def modeled_paths(path):
    """Reuse the bounded CFG walk, not a proof of all stack memory accesses."""
    image = Image("post-155-default", path)
    whole = walk(image, image.entry, 8)
    # Initial eight bytes are the assumed dummy return slot; this is depth
    # from conditional top, not entry RSP. The walker tracks RSP transitions.
    peak = whole[0][0]
    demand(peak == 1368 and whole[0][1] == 0xffffffff80002090,
           "reviewed CFG peak mismatch")
    extras = {}
    for name in ("ud", "gp", "pf", "df"):
        start = image.sym[f"embers_{name}_stub"]
        extras[name] = max(walk(image, start, r)[0][0] - r for r in range(16))
    demand(extras == dict.fromkeys(("ud", "gp", "pf", "df"), 23),
           "reviewed stub depth mismatch")
    # Use independent worst alignment overhead and stub residue, intentionally
    # overestimating their joint effect. No nesting, pre-IDT faults, NMI or
    # unknown memory aliases are covered by this illustrative arithmetic.
    ordinary = max(modeled_fault_depth(peak, extras[n], n != "ud", 15)
                   for n in ("ud", "gp", "pf"))
    ist = modeled_fault_depth(0, extras["df"], True, 15)
    return peak, whole[1], whole[2], ordinary, ist


def stack_window(early, paused, direct):
    """Reconstruct the window assuming balanced calls and dummy return slot."""
    demand(early == paused + 8, "early and paused RSP mismatch")
    entry = early + PROLOGUE_DEPTH
    top = entry + 8
    base = top - MINIMUM
    demand(top % PAGE == 0 and 0 < direct <= base < top < U64 and
           canonical_48(base) and canonical_48(top - 1) and top-direct <= RAM,
           "invalid conditional stack bounds")
    demand(base <= paused - 8 < paused <= entry < top, "RSP outside window")
    return base, top


def check_pages(leaves, tables, report, base, top, direct):
    """Check every page in the window through independently decoded leaves."""
    demand(top - base == MINIMUM and base % PAGE == 0, "invalid window size")
    for va in range(base, top, PAGE):
        row = by_va(leaves, va, PAGE)
        pa = row[1] + va-row[0]
        demand(pa == va-direct and row[3] and not row[4], "stack backing or rights")
        demand(map_kind(report["boot_map"], pa, PAGE) == (5,), "stack not kind 5")
        pool = report["initial_pool"]
        demand(not overlap(pa, pa+PAGE, pool["base"], pool["end"]),
               "stack overlaps pool")
        demand(pa not in tables, "stack overlaps table")
        for name, ranges in report["roles"].items():
            if not name.endswith("-rsp-point"):
                demand(not any(overlap(pa, pa+PAGE, x["pa"], x["pa"]+x["size"])
                               for x in ranges), "stack overlaps recorded role")


def exception_mappings(leaves, physical, virtual, df, ist, size):
    """Check only static ELF dependency translations, never live gate routing."""
    demand(size == 4 * PAGE and ist % 16 == 0, "wrong static IST extent")
    row = by_va(leaves, df, 1)
    demand(row[1] + df-row[0] == physical + df-virtual and
           not row[4] and not row[5], "DF entry mapping")
    end = ist + size
    pages = 0
    va = ist
    while va < end:
        length = min(end-va, PAGE-va%PAGE)
        row = by_va(leaves, va, length)
        demand(row[1] + va-row[0] == physical + va-virtual and
               row[3] and not row[4], "IST storage mapping")
        pages += 1
        va += length
    return pages


def synthetic_gate(low, high, ist_pointer, expected_handler, ist, size):
    """Preliminary synthetic control only; archived descriptor bytes unavailable."""
    demand(0 <= low < U64 and 0 <= high < U64, "invalid descriptor words")
    demand((low >> 16) & 0xffffffff == 0x8e010008, "wrong DF gate attributes")
    demand(high >> 32 == 0, "reserved DF gate bits")
    handler = (low & 0xffff) | ((low >> 48) << 16) | ((high & 0xffffffff) << 32)
    demand(handler == expected_handler, "wrong exact DF entry")
    demand(size == 4 * PAGE and ist_pointer == ist + size, "wrong IST1 top")


def audit(path):
    raw = path.read_bytes()
    demand(sha(raw) == ARCHIVE, "archive digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = archive.namelist()
        demand(len(names) == len(set(names)), "duplicate archive path")
        image = json.loads(archive.read(PREFIX + "image.json"))
        build = archive.read("m06-capture-build.txt").decode("ascii")
        demand(build.startswith("commit=" + HEAD + "\nprofile=default\n") and
               image["elf_sha256"] == ELF and image["feature"] == "default" and
               image["cpu"] == "max" and image["ram"] == RAM, "build identity mismatch")
        elf = archive.read(PREFIX + "kernel.elf")
        df, ist, size = exact_binary(elf)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kernel.elf"
            path.write_bytes(elf)
            peak, states, pcs, ordinary, df_depth = modeled_paths(path)
        print(f"Conditional CFG peak from stack top={peak} bytes "
              f"({states} states, {pcs} instruction addresses); "
              f"single-fault arithmetic: ordinary={ordinary}, DF IST={df_depth} bytes")
        print("Model excludes arbitrary stack memory operands/aliases, nesting, "
              "pre-IDT faults and unsupported events; not a stack capacity proof.")
        print(f"Exact ELF DF entry={df:#x}; IST storage=[{ist:#x},{ist+size:#x})")
        for launch in ("launch-a", "launch-b"):
            root = PREFIX + launch + "/"
            report = json.loads(archive.read(root + "inventory.json"))
            regs = archive.read(root + "registers.txt").decode("ascii")
            serial = archive.read(root + "serial.bin")
            demand(sha(serial) == report["serial_sha256"], "serial digest mismatch")
            text = serial.decode("ascii")

            def reg(name):
                return int(single(r"\b"+name+r"=([0-9a-fA-F]+)\b", regs), 16)

            demand(reg("RIP") == 0xffffffff80000dd1 and "HLT=1" in regs and
                   "CPL=0" in regs and not reg("RFL") & 0x200,
                   "not expected paused halt")
            demand(reg("CR3") == report["cr3"] and reg("CR4") == 0x20 and
                   reg("EFER") & 0x800, "unsupported paging state")
            early = int(single(r"^PAGING: observed BSP RSP = (0x[0-9a-f]+)$", text), 16)
            direct = int(single(r"^ADDRESS: HHDM offset = (0x[0-9a-f]+)$", text), 16)
            demand(reg("R15") == early and direct == report["hhdm_offset"] and
                   serial_base(text, "virtual") == 0xffffffff80000000,
                   "sample or image base mismatch")
            physical = serial_base(text, "physical")
            virtual = serial_base(text, "virtual")
            demand((physical, virtual) == (report["physical_base"], report["virtual_base"]),
                   "image base disagreement")
            base, top = stack_window(early, reg("RSP"), direct)
            tables = {}
            for name in names:
                if name.startswith(root + "tables/"):
                    stem = name[len(root + "tables/"):]
                    demand(re.fullmatch(r"[0-9a-f]{16}\.bin", stem), "table filename")
                    tables[int(stem[:-4], 16)] = archive.read(name)
            leaves = decode(tables, reg("CR3") & ADDR, report["physical_bits"], True)
            demand(leaves == report_leaves(report) and len(tables) == report["tables"],
                   "raw/report leaf disagreement")
            check_pages(leaves, tables, report, base, top, direct)
            ist_pages = exception_mappings(leaves, physical, virtual, df, ist, size)
            print(f"{launch}: early={early:#x} paused={reg('RSP'):#x} "
                  f"conditional window=[{base:#x},{top:#x}) 16 pages; "
                  f"entry-to-paused depth={PROLOGUE_DEPTH+8} bytes; IST storage pages={ist_pages}")
        print("Not observed: actual IDT/TSS bytes, peak depth, last use, fault margin or continuity.")


def self_test():
    direct = 0xffff800000000000
    top = direct + 0x200000
    early = top - PROLOGUE_DEPTH - 8
    base, end = stack_window(early, early-8, direct)
    demand((base, end) == (top-MINIMUM, top), "wrong reconstructed interval")
    rows = [(va, va-direct, PAGE, True, False, True)
            for va in range(base, top, PAGE)]
    report = {"boot_map": [{"base": base-direct, "length": MINIMUM, "kind": 5}],
              "initial_pool": {"base": PAGE, "end": 2*PAGE}, "roles": {}}
    check_pages(rows, {}, report, base, end, direct)
    df, ist, size = 0xffffffff80000018, 0xffffffff80004070, 4*PAGE
    low, high = 0x80008e0100080018, 0xffffffff
    synthetic_gate(low, high, ist+size, df, ist, size)
    virt, phys = 0xffffffff80000000, 0x400000
    code = (virt, phys, PAGE, False, False, False)
    stack = [(virt+i*PAGE, phys+i*PAGE, PAGE, True, False, True) for i in range(4, 9)]
    demand(exception_mappings([code, *stack], phys, virt, df, ist, size) == 5,
           "incorrect IST partial-page coverage")
    demand(modeled_fault_depth(1368, 23, True, 15) == 1454 and
           modeled_fault_depth(0, 23, True, 15) == 86 and
           modeled_fault_depth(1368, 23, False, 15) == 1446,
           "single-fault arithmetic mismatch")
    cases = [
        (lambda: modeled_fault_depth(0, 23, True, 16), "invalid fault model input"),
        (lambda: modeled_fault_depth(0, 23, 1, 0), "invalid fault model input"),
        (lambda: exact_binary(b"not the ELF"), "ELF digest mismatch"),
        (lambda: stack_window(early, early-16, direct), "early and paused RSP mismatch"),
        (lambda: stack_window(early+8, early, direct), "invalid conditional stack bounds"),
        (lambda: check_pages(rows[:-1], {}, report, base, end, direct),
         "missing/ambiguous complete interval translation"),
        (lambda: check_pages(rows, {base-direct}, report, base, end, direct),
         "stack overlaps table"),
        (lambda: exception_mappings([code, *stack[:-1]], phys, virt, df, ist, size),
         "missing/ambiguous complete interval translation"),
        (lambda: exception_mappings([(virt, phys, PAGE, False, False, True), *stack],
                                    phys, virt, df, ist, size), "DF entry mapping"),
        (lambda: synthetic_gate(low+1, high, ist+size, df, ist, size), "wrong exact DF entry"),
        (lambda: synthetic_gate(low, high | 1<<32, ist+size, df, ist, size), "reserved DF gate bits"),
        (lambda: synthetic_gate(low ^ 1<<32, high, ist+size, df, ist, size), "wrong DF gate attributes"),
        (lambda: synthetic_gate(low, high, ist, df, ist, size), "wrong IST1 top"),
    ]
    for action, reason in cases:
        try:
            action()
        except ValueError as error:
            demand(str(error) == reason, f"unexpected rejection: {error}")
        else:
            raise AssertionError(f"accepted control: {reason}")
    print(f"Exact stack reference: 5 positive, {len(cases)} rejected (host fixtures)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--self-test", action="store_true")
    options.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        audit(args.archive)
