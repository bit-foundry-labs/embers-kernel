#!/usr/bin/env python3
"""Offline #170 task 05 reference for a pinned post-#155 default build.

Only archived observations and synthetic descriptor words; no guest access.
The minimum stack window is conditional, not peak usage or a lifetime proof.
"""
import argparse
from copy import copy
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


def direct_stack_operands(depth, op, args, capacity=MINIMUM):
    """Literal RSP-based bytes only; LEA forms an address, not a read."""
    widths = {"BYTE": 1, "WORD": 2, "DWORD": 4, "QWORD": 8,
              "TBYTE": 10, "XMMWORD": 16, "YMMWORD": 32, "ZMMWORD": 64}
    intervals, formed = [], False
    for operand in args.split(","):
        if not re.search(r"\[[^\]]*\b(?:rsp|esp|sp|spl)\b", operand):
            continue
        match = re.fullmatch(
            r"\s*(?:(BYTE|WORD|DWORD|QWORD|TBYTE|XMMWORD|YMMWORD|ZMMWORD) PTR )?"
            r"\[rsp(?:([+-])(0x[0-9a-f]+))?\]\s*", operand)
        demand(match is not None, "unsupported stack addressing")
        width, sign, number = match.groups()
        offset = int(number, 16) if number else 0
        if sign == "-":
            offset = -offset
        start = offset - depth
        if op == "lea":
            demand(width is None, "unexpected LEA memory width")
            formed = True
            continue
        demand(width in widths, "unknown stack operand width")
        end = start + widths[width]
        demand(-capacity <= start < end <= 0, "stack operand outside window")
        intervals.append((start, end))
    # Register copies (including a partial stack-pointer value) and LEA
    # can seed alias chains. Report the sites without claiming dataflow.
    copied = bool(re.search(r",\s*(?:rsp|esp|sp|spl)\s*$", args))
    return intervals, formed or copied


class StackOperandSurvey:
    def __init__(self, capacity=MINIMUM):
        self.capacity = capacity
        self.depths = {}
        self.accesses = set()
        self.alias_sites = set()

    def observe(self, pc, depth, op, args):
        self.depths.setdefault(pc, set()).add(depth)
        intervals, formed = direct_stack_operands(depth, op, args, self.capacity)
        self.accesses.update((pc, start, end) for start, end in intervals)
        if formed:
            self.alias_sites.add(pc)

    def summary(self):
        demand(self.accesses, "no literal stack accesses observed in model")
        return (len({pc for pc, _, _ in self.accesses}), len(self.accesses),
                min(start for _, start, _ in self.accesses),
                max(end for _, _, end in self.accesses), len(self.alias_sites))


def copy_interval(depth, offset, size):
    start = offset - depth
    end = start + size
    demand(size > 0 and -MINIMUM <= start < end <= 0,
           "stack copy outside window")
    return start, end


def reviewed_copy_ranges(image, survey):
    """Exact-image call-site arithmetic; not general pointer dataflow."""
    anchors = {
        0xffffffff80000c65: ("lea", "rbx,[rsp+0x18]"),
        0xffffffff80000c6a: ("mov", "rdi,rbx"),
        0xffffffff80000c6d: ("call", "ffffffff80000ea0 <embers_rust_kernel::check_boot_memory>"),
        0xffffffff80000c72: ("lea", "rdi,[rsp+0x240]"),
        0xffffffff80000c7a: ("mov", "edx,0x218"),
        0xffffffff80000c7f: ("mov", "rsi,rbx"),
        0xffffffff80000d0a: ("lea", "rsi,[rsp+0x240]"),
        0xffffffff80000d12: ("mov", "edx,0x218"),
        0xffffffff80000d17: ("mov", "rdi,0xffffffff80009ca0"),
    }
    demand(all(pc in image.ins and
               (image.ins[pc][0], image.ins[pc][1].split("#", 1)[0].strip()) == ins
               for pc, ins in anchors.items()), "reviewed copy anchor mismatch")
    for pc in (0xffffffff80000c82, 0xffffffff80000d1e):
        demand(image.indirect.get(pc) == (image.sym["memcpy"],) and
               survey.depths.get(pc) == {1152}, "reviewed copy call mismatch")
    source = copy_interval(1152, 0x18, 0x218)
    temporary = copy_interval(1152, 0x240, 0x218)
    demand(source[1] <= temporary[0], "overlapping stack copies")
    # Assumes the preceding callee preserves RBX and direction flag is clear.
    # The second copy targets static storage, not another stack allocation.
    return source, temporary


def aliased_write_interval(base, size, register, op, args):
    """Decode one reviewed literal write through a known stack-derived base."""
    width = {"BYTE": 1, "WORD": 2, "DWORD": 4, "QWORD": 8}
    match = re.fullmatch(
        r"(BYTE|WORD|DWORD|QWORD) PTR \[" + register +
        r"(?:\+(0x[0-9a-f]+))?\],.+", args)
    demand(op == "mov" and match is not None, "unsupported aliased stack write")
    kind, displacement = match.groups()
    offset = int(displacement, 16) if displacement else 0
    end = offset + width[kind]
    demand(0 <= offset < end <= size, "aliased stack write outside object")
    demand(-MINIMUM <= base + offset < base + end <= 0,
           "aliased stack write outside window")
    return base + offset, base + end


def reviewed_stack_dependencies(image, survey):
    """Bound known descriptor operands and hidden result-slot writes.

    This deliberately does not implement register provenance or prove all
    paths preserve base registers. All addresses/assumptions are for the pin.
    """
    def anchor(pc, op, args, depth=None):
        demand(pc in image.ins and
               (image.ins[pc][0], image.ins[pc][1].split("#", 1)[0].strip()) ==
               (op, args), "reviewed stack dependency anchor mismatch")
        if depth is not None:
            demand(survey.depths.get(pc) == {depth},
                   "reviewed stack dependency depth mismatch")

    # The 64-bit pseudo-descriptor is a packed 2-byte limit + 8-byte base.
    # These are operands used to load descriptor registers, not the actual
    # subsequently active GDT and IDT storage or validated descriptor bytes.
    descriptor_operands = []
    for lea, load, op, displacement in (
        (0xffffffff800004d1, 0xffffffff800004d9, "lgdt", 0x240),
        (0xffffffff8000075a, 0xffffffff8000075f, "lidt", 0x18),
    ):
        anchor(lea, "lea", f"rax,[rsp+{displacement:#x}]", 1152)
        anchor(load, op, "[rax]", 1152)
        demand(image.next.get(lea) == load, "descriptor operand not adjacent")
        descriptor_operands.append(copy_interval(1152, displacement, 10))

    # The caller passes the address of a hidden result slot through RDI,
    # retained as RBX in check_boot_memory. That function in turn passes a
    # smaller result slot through RDI to initial_frame_pool twice.
    anchor(0xffffffff80000c65, "lea", "rbx,[rsp+0x18]", 1152)
    anchor(0xffffffff80000c6a, "mov", "rdi,rbx", 1152)
    anchor(0xffffffff80000c6d, "call",
           "ffffffff80000ea0 <embers_rust_kernel::check_boot_memory>", 1152)
    anchor(0xffffffff80000eae, "mov", "rbx,rdi", 1264)
    for lea, call in ((0xffffffff80000eb1, 0xffffffff80000eb6),
                      (0xffffffff80000ed8, 0xffffffff80000edd)):
        anchor(lea, "lea", "rdi,[rsp+0x8]", 1264)
        anchor(call, "call", "ffffffff80000070 <embers_rust_kernel::boot_memory::initial_frame_pool>", 1264)
        demand(image.next.get(lea) == call, "result slot operand not adjacent")

    result = copy_interval(1152, 0x18, 0x228)
    pool = copy_interval(1264, 0x8, 0x20)
    if_result = image.sym["embers_rust_kernel::check_boot_memory"]
    if_pool = image.sym["embers_rust_kernel::boot_memory::initial_frame_pool"]

    def writes(begin, end, register, interval):
        found = []
        for pc in sorted(survey.depths):
            if not begin <= pc < end:
                continue
            op, args = image.ins[pc]
            args = args.split("#", 1)[0].strip()
            if re.search(r"\[[^\]]*\b" + register + r"\b", args):
                found.append(aliased_write_interval(interval[0], interval[1]-interval[0],
                                                   register, op, args))
        demand(found and min(a for a, _ in found) == interval[0] and
               max(b for _, b in found) == interval[1],
               "reviewed result write extent mismatch")
        return len(found)

    result_writes = writes(if_result, image.sym["embers_rust_kernel::serial_write_hex"],
                           "rbx", result)
    pool_writes = writes(if_pool, image.entry, "rdi", pool)
    demand((result_writes, pool_writes) == (24, 10),
           "reviewed result write site count mismatch")
    # The 536-byte memcpy covers only the first part of the 552-byte slot.
    # Two explicit loads account for the remaining sixteen bytes.
    anchor(0xffffffff80000c88, "mov", "r14,QWORD PTR [rsp+0x230]", 1152)
    anchor(0xffffffff80000c90, "mov", "rbx,QWORD PTR [rsp+0x238]", 1152)
    source, temporary = reviewed_copy_ranges(image, survey)
    tail = (source[1], result[1])
    demand(source[0] == result[0] and tail[1]-tail[0] == 16 and
           tail == copy_interval(1152, 0x230, 16) and result[1] == temporary[0],
           "reviewed result tail mismatch")
    return descriptor_operands, result, result_writes, pool, pool_writes, tail


def modeled_paths(path):
    """Reuse the bounded CFG walk, not a proof of all stack memory accesses."""
    image = Image("post-155-default", path)
    survey = StackOperandSurvey()
    whole = walk(image, image.entry, 8, observe=survey.observe)
    # Initial eight bytes are the assumed dummy return slot; this is depth
    # from conditional top, not entry RSP. The walker tracks RSP transitions.
    peak = whole[0][0]
    demand(peak == 1368 and whole[0][1] == 0xffffffff80002090,
           "reviewed CFG peak mismatch")
    print("Entry literal RSP operand survey: sites=%d intervals=%d "
          "offsets=[%d,%d) pointer sites=%d" % survey.summary())
    print("Stack pointer formation sites:", ", ".join(hex(pc) for pc in sorted(survey.alias_sites)))
    source, temporary = reviewed_copy_ranges(image, survey)
    changed_length = copy(image)
    changed_length.ins = dict(image.ins)
    changed_length.ins[0xffffffff80000c7a] = ("mov", "edx,0x219")
    changed_target = copy(image)
    changed_target.indirect = dict(image.indirect)
    changed_target.indirect[0xffffffff80000d1e] = (image.sym["memcpy"] + 1,)
    for altered, reason in ((changed_length, "reviewed copy anchor mismatch"),
                            (changed_target, "reviewed copy call mismatch")):
        try:
            reviewed_copy_ranges(altered, survey)
        except ValueError as error:
            demand(str(error) == reason, f"unexpected copy rejection: {error}")
        else:
            raise AssertionError(f"accepted copy mutation: {reason}")
    print("Reviewed copy controls: 2 rejected (in-memory instruction mutations)")
    print(f"Reviewed 536-byte memcpy ranges from conditional top: "
          f"source={source}, temporary={temporary}; second source=temporary, "
          "destination=static KERNEL_STATE (RBX preserved, direction flag clear assumed)")
    desc, result, result_writes, pool, pool_writes, tail = reviewed_stack_dependencies(image, survey)
    print(f"Reviewed LGDT/LIDT 10-byte operands: {desc}; "
          f"hidden boot result={result} ({result_writes} write sites), "
          f"pool result={pool} ({pool_writes} write sites), two scalar tail loads={tail}")
    altered_alias = copy(image)
    altered_alias.ins = dict(image.ins)
    altered_alias.ins[0xffffffff80001328] = ("mov", "QWORD PTR [rbx+0x228],r15")
    altered_desc = copy(image)
    altered_desc.ins = dict(image.ins)
    altered_desc.ins[0xffffffff8000075f] = ("lidt", "[rcx]")
    missing_write = copy(image)
    missing_write.ins = dict(image.ins)
    missing_write.ins[0xffffffff80001270] = ("nop", "")
    for altered, reason in ((altered_alias, "aliased stack write outside object"),
                            (altered_desc, "reviewed stack dependency anchor mismatch"),
                            (missing_write, "reviewed result write site count mismatch")):
        try:
            reviewed_stack_dependencies(altered, survey)
        except ValueError as error:
            demand(str(error) == reason, f"unexpected dependency rejection: {error}")
        else:
            raise AssertionError(f"accepted dependency mutation: {reason}")
    print("Stack dependency controls: 3 rejected (in-memory instruction mutations)")
    extras = {}
    for name in ("ud", "gp", "pf", "df"):
        start = image.sym[f"embers_{name}_stub"]
        extras[name] = max(walk(image, start, r)[0][0] - r for r in range(16))
        # Model only an aligned hypothetical hardware frame top, not an
        # observed fault or the descriptor route that selected the stack.
        fault_survey = StackOperandSurvey(4 * PAGE if name == "df" else MINIMUM)
        walk(image, start, 40 if name == "ud" else 48, observe=fault_survey.observe)
        print(f"{name.upper()} modeled frame: literal RSP sites=%d intervals=%d "
              "offsets=[%d,%d) pointer sites=%d" % fault_survey.summary())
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
        print("Model excludes unresolved stack-derived aliases, nesting, "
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
    demand(direct_stack_operands(32, "mov", "QWORD PTR [rsp+0x18],rax")
           == ([(-8, 0)], False), "literal width/offset mismatch")
    demand(direct_stack_operands(32, "lea", "rax,[rsp+0x8]") == ([], True)
           and direct_stack_operands(32, "mov", "r15,rsp") == ([], True),
           "address formation confused with dereference")
    demand(copy_interval(1152, 0x18, 0x218) == (-1128, -592)
           and copy_interval(1152, 0x240, 0x218) == (-576, -40),
           "copy interval arithmetic mismatch")
    demand(aliased_write_interval(-32, 32, "rbx", "mov", "QWORD PTR [rbx+0x18],rax")
           == (-8, 0), "aliased write width mismatch")
    cases = [
        (lambda: aliased_write_interval(-32, 32, "rbx", "mov", "QWORD PTR [rbx+0x1c],rax"),
         "aliased stack write outside object"),
        (lambda: aliased_write_interval(-32, 32, "rbx", "mov", "QWORD PTR [rbx+rax*8],rax"),
         "unsupported aliased stack write"),
        (lambda: aliased_write_interval(-32, 32, "rbx", "mov", "rax,QWORD PTR [rbx]"),
         "unsupported aliased stack write"),
        (lambda: copy_interval(32, 24, 16), "stack copy outside window"),
        (lambda: copy_interval(32, 0, 0), "stack copy outside window"),
        (lambda: direct_stack_operands(4 * PAGE, "mov", "rax,QWORD PTR [rsp-0x8]", 4 * PAGE),
         "stack operand outside window"),
        (lambda: direct_stack_operands(32, "mov", "QWORD PTR [rsp+0x1c],rax"),
         "stack operand outside window"),
        (lambda: direct_stack_operands(32, "mov", "QWORD PTR [rsp+rax*8],rax"),
         "unsupported stack addressing"),
        (lambda: direct_stack_operands(32, "mov", "rax,[rsp]"),
         "unknown stack operand width"),
        (lambda: direct_stack_operands(MINIMUM, "mov", "rax,QWORD PTR [rsp-0x8]"),
         "stack operand outside window"),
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
    print(f"Exact stack reference: 9 positive, {len(cases)} rejected (host fixtures)")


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
