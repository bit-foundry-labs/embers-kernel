#!/usr/bin/env python3
"""Observe installed x86-64 descriptor and IST1 ranges under inherited QEMU CR3.

Opt-in feature only. Host QMP physical reads are read-only; this is not
kernel-owned page-table, memory-lifetime, or DMA isolation evidence.
"""

import argparse
import hashlib
from itertools import combinations
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

from check_active_pte_qmp import (
    FRAME_MASK,
    PAGE,
    Qmp,
    READY,
    canonical_48,
    check,
    register_cr3,
    segment_probe_points,
    serial_cr3,
    walk_4k_only,
    xp_word,
)
from check_elf_loads import derive_candidates, parse_loads
from check_paging_snapshot import check as validate_paging_snapshot

SIZES = {"GDT": 40, "IDT": 4096, "TSS": 104, "IST1": 16 * 1024}
ACCEPTED = "DESCRIPTOR: register state validated"
HEX = r"0x([0-9a-f]{16})"
REG_TR = re.compile(r"^TR\s*=\s*([0-9a-f]{4}) ([0-9a-f]{16}) ([0-9a-f]{8}) ", re.M)


def descriptor_ranges(serial: str, loads: list[dict[str, int]]) -> dict[str, tuple[int, int]]:
    """Require a complete, unambiguous report confined to this ELF's RW LOAD."""
    check(len(loads) == 3 and loads[2]["flags"] == 6, "expected RX/R/RW ELF")
    lines = [line.strip() for line in serial.splitlines()]
    check(lines.count(ACCEPTED) == 1 and lines.count(READY) == 1
          and not any("ERROR:" in line for line in lines),
          "descriptor acceptance or READY missing, duplicated or contradicted")
    check(sum(line.startswith("DESCRIPTOR:") for line in lines) == 10,
          "incomplete, extra or duplicated descriptor metadata")
    tr = re.findall(r"^DESCRIPTOR: TR selector = " + HEX + r"$", serial, re.M)
    check(tr == ["0000000000000018"], "TR selector is not the installed TSS selector")
    rw = loads[2]
    result = {}
    for name, expected_length in SIZES.items():
        bases = re.findall(r"^DESCRIPTOR: " + name + r" base = " + HEX + r"$",
                           serial, re.M)
        lengths = re.findall(r"^DESCRIPTOR: " + name + r" bytes = " + HEX + r"$",
                             serial, re.M)
        check(len(bases) == len(lengths) == 1,
              f"missing or duplicated {name} base/length")
        base, length = int(bases[0], 16), int(lengths[0], 16)
        end = base + length
        check(base != 0 and length == expected_length and end <= 1 << 64
              and canonical_48(base) and canonical_48(end - 1),
              f"invalid or noncanonical {name} range")
        check(rw["vaddr"] <= base and end <= rw["vaddr"] + rw["memsz"],
              f"{name} range not completely in ELF RW LOAD")
        # Distinct objects can share a page, but never a byte.
        for other, (start, size) in result.items():
            check(end <= start or start + size <= base,
                  f"{name} overlaps {other}")
        result[name] = (base, length)
    return result


def guest_error(serial: str) -> str | None:
    """Return the first finished ERROR line. The guest halts after writing it."""
    found = re.search(r"^(ERROR: .+)\n", serial, re.M)
    return found and found[1]


class PageCounts(NamedTuple):
    total: int
    nx: int


def inspect_ranges(ranges: dict[str, tuple[int, int]],
                   loads: list[dict[str, int]], candidates: list[tuple[int, int]],
                   root: int, read_word, physical_bits: int) -> dict[str, PageCounts]:
    """Check every page intersecting every descriptor/IST1 extent."""
    check(set(ranges) == set(SIZES) and len(loads) == len(candidates) == 3,
          "partial descriptor inventory")
    rw = loads[2]
    physical_base, physical_end = candidates[2]
    check(rw["flags"] == 6 and physical_end - physical_base == rw["memsz"],
          "invalid RW physical candidate")
    counts = {}
    for name, (base, length) in ranges.items():
        check(length == SIZES[name] and rw["vaddr"] <= base
              and base + length <= rw["vaddr"] + rw["memsz"],
              f"invalid {name} extent")
        points = segment_probe_points({"vaddr": base, "memsz": length})
        nx_pages = set()
        for va in points:
            physical, chain = walk_4k_only(root, va, read_word, physical_bits)
            check(physical == physical_base + va - rw["vaddr"],
                  f"{name} VA 0x{va:016x} differs from reported ELF backing")
            check(all(bool(entry & 2) for entry in chain),
                  f"{name} has a read-only ancestor or leaf PTE")
            # Four-level paging. The guest preflight requires EFER.NXE.
            check(not all(entry & 4 for entry in chain),
                  f"{name} has a user-accessible page at 0x{va:016x}")
            if any(entry & (1 << 63) for entry in chain):
                nx_pages.add(va // PAGE)
        counts[name] = PageCounts(len({va // PAGE for va in points}), len(nx_pages))
    return counts


def check_double_fault_path(registers: str, read_word, backing: int,
                            ranges: dict[str, tuple[int, int]], rx: dict[str, int]) -> None:
    """Follow the CPU's route to IST1: cached TR, IDT gate 8, then TSS byte 36.

    STR returns only the selector, so QEMU supplies the cached base and limit.
    The offsets and gate bits are literals, not values reported by the guest.
    """
    tss = ranges["TSS"][0]
    hits = REG_TR.findall(registers)
    check(len(hits) == 1 and [int(field, 16) for field in hits[0]] == [0x18, tss, 103],
          "cached TR does not describe the reported TSS")
    gate = backing + ranges["IDT"][0] + 8 * 16
    low, high = read_word(gate), read_word(gate + 8)
    check((low >> 16) & 0xFFFF_FFFF == 0x8E01_0008, "#DF gate does not select IST1")
    handler = low & 0xFFFF | (low >> 48) << 16 | (high & 0xFFFF_FFFF) << 32
    check(rx["vaddr"] <= handler < rx["vaddr"] + rx["memsz"],
          "#DF handler is outside the ELF RX LOAD")
    check(read_word(backing + tss + 36) == sum(ranges["IST1"]),
          "TSS byte 36 does not hold the IST1 top")


def require_packaged_kernel(image: bytes, packaged: bytes) -> None:
    check(packaged == image, "descriptor ISO kernel differs from build ELF")


def run(cpu: str, iso: Path, elf: Path) -> None:
    check(cpu in ("max", "qemu64"), "unexpected QEMU CPU profile")
    image = elf.read_bytes()
    loads = parse_loads(image)
    with tempfile.TemporaryDirectory(prefix="embers-descriptors-") as temp:
        root_path = Path(temp)
        # Inspect and boot the same private copy, even if the build paths change.
        disk = root_path / "boot.iso"
        shutil.copyfile(iso, disk)
        embedded = root_path / "kernel.elf"
        subprocess.run(["xorriso", "-osirrox", "on", "-indev", disk, "-extract",
                        "/boot/embers.elf", embedded], check=True, timeout=30)
        packaged = embedded.read_bytes()
        require_packaged_kernel(image, packaged)

        # Negative control on host bytes only. Never boot a modified image.
        rx = loads[0]
        check(rx["filesz"] > 0, "empty executable payload")
        altered = bytearray(packaged)
        altered[rx["offset"]] ^= 1
        check(parse_loads(altered) == loads, "control changed ELF layout")
        try:
            require_packaged_kernel(image, bytes(altered))
        except ValueError:
            pass
        else:
            raise AssertionError("accepted changed descriptor kernel with identical layout")
        print(f"Descriptor ELF SHA256={hashlib.sha256(image).hexdigest()}")
        print("PASS: descriptor ISO kernel matched; same-layout payload change rejected")

        serial_path = root_path / "serial.log"
        qmp_path = root_path / "qmp.sock"
        process = subprocess.Popen([
            "qemu-system-x86_64", "-cpu", cpu, "-m", "256M",
            "-cdrom", str(disk.resolve()), "-display", "none",
            "-serial", f"file:{serial_path}", "-monitor", "none",
            "-qmp", f"unix:{qmp_path},server=on,wait=off",
            "-no-reboot", "-no-shutdown",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        monitor = None
        try:
            deadline = time.monotonic() + 15
            serial = ""
            while time.monotonic() < deadline:
                check(process.poll() is None, "QEMU exited before READY")
                if serial_path.exists():
                    serial = serial_path.read_text(errors="replace")
                    if READY in serial:
                        break
                    error = guest_error(serial)
                    check(error is None, f"feature guest halted: {error}")
                time.sleep(0.05)
            else:
                raise ValueError("feature guest did not report READY within 15 seconds")
            observed_cr3 = serial_cr3(serial)
            physical_bits = validate_paging_snapshot(serial)
            ranges = descriptor_ranges(serial, loads)
            candidates = derive_candidates(loads, serial)

            monitor = Qmp(qmp_path)
            monitor.execute("stop")
            check(monitor.execute("query-status").get("running") is False,
                  "QEMU did not stop before inspecting memory")
            registers = monitor.hmp("info registers")
            live_cr3 = register_cr3(registers)
            check(live_cr3 == observed_cr3,
                  "live CR3 differs from feature guest serial evidence")
            check_selectors(monitor.hmp("info registers"))
            entries = {}

            def read_word(address: int) -> int:
                if address not in entries:
                    entries[address] = xp_word(monitor.hmp(f"xp /1gx 0x{address:x}"))
                return entries[address]

            checked = inspect_ranges(
                ranges, loads, candidates, live_cr3 & FRAME_MASK,
                read_word, physical_bits)
            # The walk above proved this backing for the whole IDT and TSS.
            check_double_fault_path(registers, read_word,
                                    candidates[2][0] - loads[2]["vaddr"], ranges, loads[0])
            print(f"PASS: {cpu} installed descriptors and IST1 under inherited CR3")
            for name, pages in checked.items():
                print(f"  {name}: {pages.total} supervisor RW pages with expected ELF backing, "
                      f"NX={pages.nx}, executable={pages.total - pages.nx}")
            print("  QMP observation only; not a kernel-owned CR3 or frame authority")
        finally:
            if monitor is not None:
                monitor.close()
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


def check_selectors(registers: str) -> None:
    """Every segment register must hold null or a selector inside the 40-byte GDT."""
    found = re.findall(r"^([C-GS]S) *=([0-9a-f]{4}) ", registers, re.M)
    check(sorted(found) == [("CS", "0008"), ("DS", "0010"), ("ES", "0010"),
                            ("FS", "0000"), ("GS", "0000"), ("SS", "0010")],
          f"unexpected segment selectors: {found}")


def self_test() -> None:
    va = 0xFFFF_FFFF_8000_0000
    rw = va + 4 * PAGE
    loads = [
        {"vaddr": va, "memsz": PAGE, "flags": 5},
        {"vaddr": va + PAGE, "memsz": PAGE, "flags": 4},
        {"vaddr": rw, "memsz": 10 * PAGE, "flags": 6},
    ]
    physical_rw = 0x100000
    candidates = [(0x200000, 0x201000), (0x201000, 0x202000),
                  (physical_rw, physical_rw + 10 * PAGE)]
    bases = {
        "GDT": rw + 0x40,
        "IDT": rw + PAGE + 0x80,
        "TSS": rw + 0x140,
        "IST1": rw + 3 * PAGE + 0x10,
    }
    lines = []
    for name, length in SIZES.items():
        lines.append(f"DESCRIPTOR: {name} base = 0x{bases[name]:016x}")
        lines.append(f"DESCRIPTOR: {name} bytes = 0x{length:016x}")
    lines += ["DESCRIPTOR: TR selector = 0x0000000000000018", ACCEPTED, READY]
    valid = "\n".join(lines) + "\n"
    ranges = descriptor_ranges(valid, loads)

    # The host reads the log while the guest writes it, so wait for the line end.
    halted = "ERROR: descriptor state disagrees with statics"
    check(guest_error(valid) is None, "error reported for a valid log")
    check(guest_error("BOOT: started\n" + halted) is None, "unfinished error line reported")
    check(guest_error("BOOT: started\n" + halted + "\n") == halted, "guest error not reported")

    root = 0x1000
    indices = [(rw >> shift) & 511 for shift in (39, 30, 21, 12)]
    cells = {
        root + indices[0] * 8: 0x2003,
        0x2000 + indices[1] * 8: 0x3003,
        0x3000 + indices[2] * 8: 0x4003,
    }
    for page in range(10):
        leaf = 0x4000 + ((rw + page * PAGE) >> 12 & 511) * 8
        cells[leaf] = (physical_rw + page * PAGE) | 3
    def inspect(entries):
        return inspect_ranges(ranges, loads, candidates, root, entries.__getitem__, 40)

    baseline = inspect(cells)
    check(baseline == {
        "GDT": PageCounts(1, 0), "IDT": PageCounts(2, 0),
        "TSS": PageCounts(1, 0), "IST1": PageCounts(5, 0),
    }, "incorrect executable page counts")

    def rejected(action, label: str) -> None:
        try:
            action()
        except (ValueError, KeyError):
            return
        raise AssertionError(f"invalid descriptor evidence accepted: {label}")

    rejected(lambda: descriptor_ranges("", loads), "missing data")
    rejected(lambda: descriptor_ranges(valid + valid, loads), "duplicate report")
    rejected(lambda: descriptor_ranges(valid.replace(
        "0x0000000000000018", "0x0000000000000000"), loads), "wrong TR selector")
    rejected(lambda: descriptor_ranges(valid.replace(
        f"0x{bases['GDT']:016x}", "0x0000800000000000"), loads), "noncanonical GDT")
    rejected(lambda: descriptor_ranges(valid.replace(
        "DESCRIPTOR: TSS bytes = 0x0000000000000068",
        "DESCRIPTOR: TSS bytes = 0x0000000000000067"), loads), "incorrect TSS size")
    rejected(lambda: descriptor_ranges(valid, [*loads[:2],
        {"vaddr": rw, "memsz": 2 * PAGE, "flags": 6}]), "truncated RW ELF")

    def moved(name: str, address: int) -> str:
        return valid.replace(f"{name} base = 0x{bases[name]:016x}",
                             f"{name} base = 0x{address:016x}")

    for first, second in combinations(SIZES, 2):
        report = moved(second, bases[first])
        rejected(lambda: descriptor_ranges(report, loads), f"{first}/{second} overlap")
    # Test the half-open boundary in both address orders.
    for first, second in (("GDT", "TSS"), ("TSS", "GDT")):
        end = bases[first] + SIZES[first]
        descriptor_ranges(moved(second, end), loads)
        report = moved(second, end - 1)
        rejected(lambda: descriptor_ranges(report, loads), "one-byte overlap")

    rejected(lambda: descriptor_ranges(moved("GDT", va + PAGE), loads), "GDT below RW LOAD")
    rejected(lambda: descriptor_ranges(valid.replace(ACCEPTED, "DESCRIPTOR: other"), loads),
             "missing acceptance")
    rejected(lambda: descriptor_ranges(valid + "ERROR: late\n", loads), "contradicting ERROR")
    rejected(lambda: descriptor_ranges(valid + "DESCRIPTOR: LDT\n", loads), "extra metadata")

    backing = physical_rw - rw
    gate, ist1 = backing + bases["IDT"] + 8 * 16, backing + bases["TSS"] + 36
    words = {gate: 0x8000_8E01_0008_0018, gate + 8: 0xFFFF_FFFF,
             ist1: bases["IST1"] + SIZES["IST1"]}
    registers = f"TR =0018 {bases['TSS']:016x} 00000067 00008900 DPL=0 TSS64-avl\r\n"

    def df_path(text: str, changed: dict[int, int]) -> None:
        check_double_fault_path(text, {**words, **changed}.__getitem__, backing, ranges, loads[0])

    df_path(registers, {})
    for old, new in (("=0018", "=0010"), ("00000067", "00000023"), ("TR", "LDT"),
                     (f"{bases['TSS']:016x}", f"{bases['TSS'] + PAGE:016x}")):
        rejected(lambda: df_path(registers.replace(old, new), {}), f"TR {new}")
    # These flips give IST0, IST2, a not-present gate, a trap gate and a wrong selector.
    for flip in (1 << 32, 3 << 32, 1 << 47, 1 << 40, 0x18 << 16):
        rejected(lambda: df_path(registers, {gate: words[gate] ^ flip}), f"gate bits 0x{flip:x}")
    rejected(lambda: df_path(registers, {gate + 8: 0}), "#DF handler outside RX")
    rejected(lambda: df_path(registers, {ist1: bases["IST1"]}), "IST1 base instead of top")

    for name, (base, length) in ranges.items():
        last = base + length - 1
        # Visit the subject first even when another object shares its page.
        ordered = {name: ranges[name], **ranges}
        missing = dict(cells)
        missing[0x4000 + ((last >> 12) & 511) * 8] &= ~1
        rejected(lambda: inspect_ranges(
            ordered, loads, candidates, root, missing.__getitem__, 40),
            f"{name} final page absent")

    # Only the final IST1 page has user access at every level.
    last_leaf = 0x4000 + (((bases["IST1"] + SIZES["IST1"] - 1) >> 12) & 511) * 8
    path = [root + indices[0] * 8, 0x2000 + indices[1] * 8,
            0x3000 + indices[2] * 8, last_leaf]
    user = dict(cells)
    for address in path:
        user[address] |= 4
    try:
        inspect(user)
    except ValueError as error:
        check("IST1 has a user-accessible page" in str(error), "unexpected rejection")
    else:
        raise AssertionError("user-accessible IST1 accepted")

    for address in path:
        blocked = dict(cells)
        blocked[address] &= ~2
        rejected(lambda: inspect(blocked), "read-only level")
        restricted = dict(user)
        restricted[address] &= ~4
        check(inspect(restricted) == baseline, "one supervisor level must suffice")
        nx = dict(cells)
        nx[address] |= 1 << 63
        expected = 1 if address == last_leaf else 5
        check(inspect(nx)["IST1"] == PageCounts(5, expected), "wrong effective NX count")

    corrupted = dict(cells)
    corrupted[0x4000 + ((rw + 4 * PAGE) >> 12 & 511) * 8] = 0x300003
    rejected(lambda: inspect_ranges(
        ranges, loads, candidates, root, corrupted.__getitem__, 40), "physical mismatch")
    absent = dict(cells)
    absent[0x4000 + ((rw + 4 * PAGE) >> 12 & 511) * 8] &= ~1
    rejected(lambda: inspect_ranges(
        ranges, loads, candidates, root, absent.__getitem__, 40), "nonpresent page")
    readonly = dict(cells)
    readonly[0x4000 + ((rw + 4 * PAGE) >> 12 & 511) * 8] &= ~2
    rejected(lambda: inspect_ranges(
        ranges, loads, candidates, root, readonly.__getitem__, 40), "read-only page")

    selectors = "".join(f"{name} ={value} 0000000000000000 00000000 00000000\r\n"
                        for name, value in (("ES", "0010"), ("CS", "0008"), ("SS", "0010"),
                                            ("DS", "0010"), ("FS", "0000"), ("GS", "0000")))
    check_selectors(selectors)
    # 0x30 is the selector that Limine leaves in FS and GS.
    for name in ("FS", "GS"):
        rejected(lambda: check_selectors(selectors.replace(f"{name} =0000", f"{name} =0030")),
                 f"{name} beyond the GDT")
    rejected(lambda: check_selectors(selectors.split("\r\n", 1)[1]), "missing ES")
    print("PASS: descriptor range and PTE negative fixtures (host-only)")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--self-test", action="store_true")
    args.add_argument("--cpu", choices=("qemu64", "max"))
    args.add_argument("--iso", type=Path)
    args.add_argument("--elf", type=Path)
    parsed = args.parse_args()
    try:
        if parsed.self_test:
            check(parsed.cpu is None and parsed.iso is None and parsed.elf is None,
                  "self-test takes no QEMU arguments")
            self_test()
        else:
            check(parsed.cpu and parsed.iso and parsed.elf,
                  "live mode needs --cpu, --iso and --elf")
            run(parsed.cpu, parsed.iso, parsed.elf)
    except (OSError, ValueError, KeyError, TimeoutError) as error:
        raise SystemExit(f"FAIL: {error}") from error
