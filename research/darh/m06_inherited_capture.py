#!/usr/bin/env python3
"""Independent review-only inherited-tree evidence, never a gate or authority."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid

PAGE = 4096
RAM = 256 << 20
MASK = ((1 << 52) - 1) & -PAGE
READY = b"READY: Embers Rust no_std entry reached."
LIMIT = 32768
RING = 1 << 20


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tree(root, bits, read, nx_enabled):
    """Enumerate each reachable virtual leaf, keeping shared paths distinct."""
    require(32 <= bits <= 52, "MAXPHYADDR")
    tables, leaves, levels = {}, [], {}
    visits = 0

    def walk(pa, level, prefix, rw, user, nx, path):
        nonlocal visits
        visits += 1
        require(visits <= LIMIT, "table visit budget")
        require(0 < pa <= RAM - PAGE and pa % PAGE == 0, "table outside RAM")
        require(pa not in path, "ancestor cycle")
        require(levels.setdefault(pa, level) == level, "cross-level table reuse")
        if pa not in tables:
            raw = read(pa, PAGE)
            require(len(raw) == PAGE, "short table read")
            tables[pa] = raw
        shift = 12 + 9 * (level - 1)
        for i, entry in enumerate(struct.unpack("<512Q", tables[pa])):
            if not entry & 1:
                continue
            physical = entry & MASK
            require(physical >> bits == 0, "reserved physical width")
            require(nx_enabled or not entry >> 63, "NX without NXE")
            v = prefix | (i << shift)
            rights = (rw and bool(entry & 2), user and bool(entry & 4),
                      nx or bool(entry >> 63))
            large = level > 1 and bool(entry & 128)
            require(not (large and level == 4), "PML4 PS")
            if level == 1 or large:
                size = 1 << shift
                if large:
                    require(not physical & (size - 1) & ~(1 << 12), "huge reserved alignment")
                    physical &= -size
                va = v | (0xffff000000000000 if v & (1 << 47) else 0)
                leaves.append(dict(va=va, pa=physical, size=size, rw=rights[0],
                                   user=rights[1], nx=rights[2], raw=entry,
                                   path=path + [pa]))
                require(len(leaves) <= LIMIT, "leaf budget")
            else:
                walk(physical, level - 1, v, *rights, path + [pa])

    walk(root, 4, 0, True, True, False, [])
    require(leaves, "empty root")
    return tables, leaves


def translate(leaves, va):
    rows = [x for x in leaves if x["va"] <= va < x["va"] + x["size"]]
    require(len(rows) == 1, "unmapped or ambiguous VA")
    row = rows[0]
    return row["pa"] + va - row["va"], row


def extent(leaves, va, size):
    require(0 < size <= RAM and 0 <= va < (1 << 64) and va + size <= 1 << 64,
            "invalid extent")
    rows = []
    while size:
        pa, leaf = translate(leaves, va)
        n = min(size, PAGE - va % PAGE)
        require(pa + n <= RAM, "role backing outside RAM")
        rows.append(dict(va=va, pa=pa, size=n, rw=leaf["rw"], user=leaf["user"],
                         nx=leaf["nx"], leaf_size=leaf["size"]))
        va, size = va + n, size - n
    return rows


def identity(expected, serial, snapshot):
    require(uuid.UUID(expected).int != 0, "zero launch")
    require(serial["launch"] == snapshot["launch"] == expected, "wrong launch")
    require(serial["root"] == snapshot["root"], "root mismatch")
    require(serial["sha256"] == digest(serial["bytes"]), "serial digest mismatch")
    require(serial["sequence"] < snapshot["sequence"], "capture ordering")


def fixtures():
    pages = {p: bytearray(PAGE) for p in (4096, 8192, 12288, 16384)}
    def put(p, i, word):
        struct.pack_into("<Q", pages[p], i * 8, word)
    put(4096, 0, 8192 | 3)
    put(4096, 511, 8192 | 3)  # shared table; two virtual paths
    put(8192, 0, 12288 | 3)
    put(8192, 1, (1 << 30) | 131)
    put(12288, 0, 16384 | 3)
    put(12288, 1, (1 << 21) | 131 | (1 << 12))
    put(16384, 0, 0x9000 | 3)
    def read(pa, n):
        return bytes(pages[pa][:n])
    tables, leaves = tree(4096, 36, read, True)
    require(len(tables) == 4 and len(leaves) == 6, "shared table enumeration")
    require(translate(leaves, 0xffff_ff80_0000_0000)[0] == 0x9000, "canonical alias")
    require(translate(leaves, 0x201234)[0] == 0x201234, "huge offset/PAT")
    require(translate(leaves, 0x40001234)[0] == 0x40001234, "1GiB offset")
    failures = 0
    for p, i, bad in [(4096, 0, 4096 | 3), (4096, 0, 8192 | 131),
                      (8192, 0, 1 << 36 | 3), (12288, 1, 0x202000 | 131),
                      (16384, 0, 0x9003 | (1 << 63)), (8192, 0, RAM | 3),
                      (8192, 0, 8192 | 3)]:
        old = struct.unpack_from("<Q", pages[p], i * 8)[0]
        put(p, i, bad)
        try:
            tree(4096, 36, read, False)
        except ValueError:
            failures += 1
        else:
            raise AssertionError("bad tree accepted")
        finally:
            put(p, i, old)
    aid, bid = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))
    a = dict(launch=aid, root=4096, sha256=digest(b"same"), bytes=b"same", sequence=3)
    b = dict(a, launch=bid)
    state = dict(launch=aid, root=4096, sequence=5)
    identity(aid, a, state)
    for wrong in (b, dict(a, root=8192), dict(a, bytes=b"other"), dict(a, sequence=6)):
        try:
            identity(aid, wrong, state)
        except ValueError:
            failures += 1
        else:
            raise AssertionError("wrong identity accepted")
    zero = str(uuid.UUID(int=0))
    for bad_seq in (dict(a, sequence=5),):
        try:
            identity(aid, bad_seq, state)
        except ValueError:
            failures += 1
        else:
            raise AssertionError("equal sequence accepted")
    try:
        identity(zero, dict(a, launch=zero), dict(state, launch=zero))
    except ValueError:
        failures += 1
    else:
        raise AssertionError("zero UUID accepted")
    # Unaligned root, inherited upper-table NX/RW rights, and out-of-RAM extent.
    try:
        tree(4097, 36, read, True)
    except ValueError:
        failures += 1
    else:
        raise AssertionError("unaligned root accepted")
    put(4096, 0, (8192 | 1) | (1 << 63))
    _, perm_leaves = tree(4096, 36, read, True)
    leaf0 = translate(perm_leaves, 0x0)[1]
    require(leaf0["nx"] and not leaf0["rw"], "parent NX/RW inheritance")
    put(4096, 0, 8192 | 3)
    put(16384, 1, RAM | 3)
    _, ram_leaves = tree(4096, 36, read, True)
    try:
        extent(ram_leaves, 0x1000, PAGE)
    except ValueError:
        failures += 1
    else:
        raise AssertionError("out-of-RAM leaf extent accepted")
    # Boot-map selector controls matching rust-kernel memory::select_boot_pool.
    low = dict(base=1 << 20, length=16 * PAGE, kind=0)
    require(select_pool([low]) == dict(base=1 << 20, end=(1 << 20) + 16 * PAGE, pages=16),
            "pool selection")
    for bad_map in (
        [low, dict(base=1 << 20, length=PAGE, kind=1)],
        [low, dict(base=(1 << 64) - 4095, length=1, kind=0)],
    ):
        try:
            select_pool(bad_map)
        except ValueError:
            failures += 1
        else:
            raise AssertionError("invalid boot map accepted")
    print(f"PASS: 7 positive tree/identity/pool checks; {failures} negative controls (fixtures only)")


def select_pool(regions):
    """Validate boot map entries and return the lowest usable span >= 1 MiB."""
    require(0 < len(regions) <= 128, "map count")
    checked = []
    for region in regions:
        base, length, kind = region["base"], region["length"], region["kind"]
        require(length > 0 and base + length < 1 << 64, "map region range")
        for earlier in checked:
            require(not (base < earlier["base"] + earlier["length"] and
                         earlier["base"] < base + length and
                         (kind in (0, 5) or earlier["kind"] in (0, 5))), "map overlap")
        checked.append(dict(base=base, length=length, kind=kind))
    spans = []
    for region in checked:
        if region["kind"] != 0:
            continue
        first = max(region["base"], 1 << 20)
        # Match Rust page_align_up checked addition rather than wrapping/skipping.
        require(first <= (1 << 64) - PAGE, "pool alignment overflow")
        start = (first + PAGE - 1) & -PAGE
        end = (region["base"] + region["length"]) & -PAGE
        if end - start >= 16 * PAGE:
            spans.append((start, end))
    require(spans, "no initial numeric pool")
    start, end = min(spans)
    return dict(base=start, end=end, pages=(end - start) // PAGE)


def role_inventory(elf, leaves, read):
    # ELF virtual extents from independent binutils, not guest serial candidates.
    loads = []
    for line in subprocess.check_output(["readelf", "-W", "-l", elf], text=True).splitlines():
        cols = line.split()
        if cols and cols[0] == "LOAD":
            loads.append((int(cols[2], 16), int(cols[5], 16)))
    require(loads, "no LOADs")
    symbols = {}
    for line in subprocess.check_output(["nm", "-n", "-S", "-C", elf], text=True).splitlines():
        cols = line.split(maxsplit=3)
        if len(cols) == 4 and re.fullmatch("[0-9a-f]+", cols[1]):
            symbols[cols[3]] = (int(cols[0], 16), int(cols[1], 16))

    def words(va, n):
        result = b"".join(read(x["pa"], x["size"]) for x in extent(leaves, va, n * 8))
        return struct.unpack(f"<{n}Q", result)

    # Exact repr(C) request layout in boot_addresses.rs: 4 ID words,
    # revision, response pointer; response = revision, PA base, VA base.
    name = "embers_rust_kernel::boot_addresses::EXECUTABLE_ADDRESS_REQUEST"
    va, size = symbols[name]
    require(size == 48, "request ABI size")
    fields = words(va, 6)
    require(fields[:5] == (0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                          0x71ba76863cc55f63, 0xb2644a48c516a487, 0), "request ABI/ID")
    pointer = fields[5]
    require(pointer and pointer % 8 == 0, "response pointer")
    revision, physical, virtual = words(pointer, 3)
    require(revision == 0 and physical % PAGE == virtual % PAGE == 0 and
            0 < physical < RAM and virtual == min(v for v, _ in loads), "response fields")
    roles = {}
    for i, (v, n) in enumerate(loads):
        rows = extent(leaves, v, n)
        require(all(x["pa"] == physical + x["va"] - virtual for x in rows),
                "LOAD backing differs from live Limine response")
        roles[f"LOAD-{i}"] = rows
    for name, (v, n) in symbols.items():
        if name.endswith(("::GDT", "::IDT", "::TSS", "::DOUBLE_FAULT_STACK",
                          "::HHDM_REQUEST", "::MEMORY_MAP_REQUEST",
                          "::EXECUTABLE_ADDRESS_REQUEST")):
            roles[name] = extent(leaves, v, n)
    for req in (
        "embers_rust_kernel::arch::GDT",
        "embers_rust_kernel::arch::IDT",
        "embers_rust_kernel::arch::TSS",
        "embers_rust_kernel::arch::DOUBLE_FAULT_STACK",
        "embers_rust_kernel::boot_addresses::HHDM_REQUEST",
    ):
        require(req in roles, f"missing role symbol {req}")
    hhdm_va, hhdm_size = symbols["embers_rust_kernel::boot_addresses::HHDM_REQUEST"]
    require(hhdm_size == 48, "hhdm request ABI size")
    hfields = words(hhdm_va, 6)
    require(hfields[:5] == (0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                            0x48dcf1cb8ad2b852, 0x63984e959a98244b, 0), "hhdm request ABI/ID")
    hp = hfields[5]
    require(hp and hp % 8 == 0, "hhdm response pointer")
    hhdm_rev, hhdm_offset = words(hp, 2)
    require(hhdm_rev == 0 and hhdm_offset >= 0xffff800000000000 and hhdm_offset % PAGE == 0,
            "hhdm response fields")
    roles["hhdm-response"] = extent(leaves, hp, 16)
    roles["executable-address-response"] = extent(leaves, pointer, 24)
    # The map response layout is fixed by boot_memory.rs. This identifies
    # bootloader metadata at the pause, not all owners or allocator lifetime.
    mapva, mapsize = symbols["embers_rust_kernel::boot_memory::MEMORY_MAP_REQUEST"]
    require(mapsize == 48, "memory map request ABI size")
    fields = words(mapva, 6)
    require(fields[:5] == (0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                          0x67cf3d9d378a806f, 0xe304acdfc50c3c62, 0), "map request ABI/ID")
    mp = fields[5]
    require(mp and mp % 8 == 0, "map response pointer")
    rev, count, pointers = words(mp, 3)
    require(rev == 0 and 0 < count <= 128 and pointers and pointers % 8 == 0, "map header")
    roles["memory-map-response"] = extent(leaves, mp, 24)
    roles["memory-map-pointer-array"] = extent(leaves, pointers, count * 8)
    regions = []
    for i, entry in enumerate(words(pointers, count)):
        require(entry and entry % 8 == 0, "map entry pointer")
        base, length, kind = words(entry, 3)
        regions.append(dict(base=base, length=length, kind=kind))
        roles[f"memory-map-entry-{i}"] = extent(leaves, entry, 24)
    pool = select_pool(regions)
    return dict(roles=roles, hhdm_offset=hhdm_offset, physical_base=physical,
                virtual_base=virtual, boot_map=regions, initial_pool=pool)


def capture(args, disk, out):
    # Use existing QMP framing only; independent acquisition and traversal.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from check_active_pte_qmp import Qmp, serial_cr3, register_cr3, register_rsp, serial_bsp_rsp
    from check_paging_snapshot import check as paging
    launch = str(uuid.uuid4())
    out.mkdir()
    transcript = out / "qmp.jsonl"
    with tempfile.TemporaryDirectory(prefix="m06-qmp-") as d:
        loc = Path(d)
        sock = loc / "qmp"
        cmd = ["qemu-system-x86_64", "-uuid", launch, "-cpu", args.cpu, "-m", "256M",
               "-smp", "1", "-accel", "tcg", "-net", "none", "-cdrom", str(disk),
               "-display", "none", "-monitor", "none", "-no-reboot", "-no-shutdown",
               "-chardev", f"ringbuf,id=bootserial,size={RING}",
               "-serial", "chardev:bootserial", "-qmp", f"unix:{sock},server=on,wait=off"]
        cmd += ["-bios", str(args.firmware.resolve())]
        (out / "command.json").write_text(json.dumps(cmd))
        with (out / "qemu.stderr").open("wb") as err:
            process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=err)
            mon = None
            try:
                deadline = time.monotonic() + 75
                while not sock.exists() and time.monotonic() < deadline:
                    require(process.poll() is None, "QEMU exited")
                    time.sleep(.05)
                mon = Qmp(sock)
                sequence = 0
                def q(command, arguments=None):
                    nonlocal sequence
                    value = mon.execute(command, arguments)
                    sequence += 1
                    with transcript.open("a") as f:
                        f.write(json.dumps(dict(sequence=sequence, execute=command,
                                                arguments=arguments, result=value)) + "\n")
                    return value
                def verify_uuid():
                    require(str(uuid.UUID(q("query-uuid")["UUID"])) == launch, "QMP UUID mismatch")
                def drain():
                    return base64.b64decode(q("ringbuf-read", dict(device="bootserial", size=RING,
                                                                  format="base64")), validate=True)
                verify_uuid()
                serial = b""
                while READY not in serial and time.monotonic() < deadline:
                    require(process.poll() is None, "QEMU exited before READY")
                    serial += drain()
                    require(len(serial) < RING, "serial budget/ring loss possible")
                    time.sleep(.05)
                q("stop")
                require(q("query-status")["running"] is False, "not paused")
                serial += drain()
                (out / "serial.bin").write_bytes(serial)
                require(len(serial) < RING and serial.count(READY) == 1 and b"ERROR:" not in serial,
                        "missing/duplicate READY, error, or ring budget")
                text = serial.decode("ascii").replace("\r\n", "\n")
                bits = paging(text)
                reported = serial_cr3(text)
                envelope = dict(launch=launch, root=reported, sequence=sequence,
                                sha256=digest(serial), bytes=serial)
                verify_uuid()
                regs = q("human-monitor-command", {"command-line": "info registers"})
                (out / "registers.txt").write_text(regs)
                actual = register_cr3(regs)
                require(actual == reported, "serial and paused CR3 differ")
                def reg(name):
                    hits = re.findall(r"\b" + name + r"\s*=\s*(?:0x)?([0-9a-fA-F]+)\b", regs)
                    require(len(hits) == 1, f"missing/duplicate {name}")
                    return int(hits[0], 16)
                cr4, efer = reg("CR4"), reg("EFER")
                require(reg("CR0") & (1 << 31) and cr4 & 32 and not cr4 & (1 << 12)
                        and efer & (1 << 10), "unsupported paging mode")
                require(not cr4 & (1 << 17), "PCID unsupported")
                root = actual & MASK
                require(root >> bits == 0, "CR3 physical width")
                def read(pa, size):
                    require(0 <= pa < RAM and 0 < size <= PAGE and pa + size <= RAM, "read bound")
                    dest = loc / "read.bin"
                    dest.unlink(missing_ok=True)
                    q("pmemsave", dict(val=pa, size=size, filename=str(dest)))
                    data = dest.read_bytes()
                    require(len(data) == size, "short physical read")
                    # Keep small raw metadata reads; table pages are stored separately.
                    if size != PAGE:
                        with (out / "metadata-reads.jsonl").open("a") as f:
                            f.write(json.dumps(dict(pa=pa, size=size, hex=data.hex())) + "\n")
                    return data
                tables, leaves = tree(root, bits, read, bool(efer & (1 << 11)))
                roles = role_inventory(args.elf, leaves, read)
                for kind in ("physical", "virtual"):
                    hits = re.findall(r"^ADDRESS: executable " + kind + r" base = 0x([0-9a-f]{16})$", text, re.M)
                    require(len(hits) == 1 and int(hits[0], 16) == roles[kind + "_base"],
                            "live response/serial executable base mismatch")
                hhdm_hits = re.findall(r"^ADDRESS: HHDM offset = 0x([0-9a-f]{16})$", text, re.M)
                require(len(hhdm_hits) == 1 and int(hhdm_hits[0], 16) == roles["hhdm_offset"],
                        "live HHDM response/serial offset mismatch")
                c1_hits = re.findall(r"^MEMORY: frame claim 1 = 0x([0-9a-f]{16})$", text, re.M)
                c2_hits = re.findall(r"^MEMORY: frame claim 2 = 0x([0-9a-f]{16})$", text, re.M)
                rem_hits = re.findall(r"^MEMORY: remaining pages in selected span = 0x([0-9a-f]{16})$", text, re.M)
                pool = roles["initial_pool"]
                require(len(c1_hits) == len(c2_hits) == len(rem_hits) == 1
                        and int(c1_hits[0], 16) == pool["base"]
                        and int(c2_hits[0], 16) == pool["base"] + PAGE
                        and int(rem_hits[0], 16) == pool["pages"] - 2,
                        "serial boot pool claims disagree with raw memory map")
                for label, rsp in (("early", serial_bsp_rsp(text)), ("paused", register_rsp(regs))):
                    roles["roles"][label + "-rsp-point"] = extent(leaves, rsp - 8, 8)
                # Explicit overlapping physical leaf aliases for each role page;
                # not a proof that the set of live roles is exhaustive.
                for rows in roles["roles"].values():
                    for row in rows:
                        row["aliases"] = [leaf["va"] + max(0, row["pa"] - leaf["pa"])
                                          for leaf in leaves if row["pa"] < leaf["pa"] + leaf["size"]
                                          and leaf["pa"] < row["pa"] + row["size"]]
                tabledir = out / "tables"
                tabledir.mkdir()
                for pa, data in tables.items():
                    (tabledir / f"{pa:016x}.bin").write_bytes(data)
                require(q("query-status")["running"] is False, "capture resumed")
                verify_uuid()
                end_regs = q("human-monitor-command", {"command-line": "info registers"})
                require(end_regs == regs, "registers changed during pause")
                snapshot = dict(launch=launch, root=actual, sequence=sequence)
                identity(launch, envelope, snapshot)
                report = dict(launch=launch, cr3=actual, physical_bits=bits, tables=len(tables),
                              leaves=leaves, serial_sha256=envelope["sha256"],
                              serial_sequence=envelope["sequence"], snapshot_sequence=sequence,
                              **roles)
                (out / "inventory.json").write_text(json.dumps(report, indent=2))
                print(f"{launch}: root={root:#x}, tables={len(tables)}, leaves={len(leaves)}, "
                      f"LOAD and {len(roles['roles'])} total role/sample extents")
                return envelope, snapshot
            finally:
                if mon:
                    mon.close()
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--cpu", choices=("max", "qemu64"), default="max")
    parser.add_argument("--iso", type=Path)
    parser.add_argument("--elf", type=Path)
    parser.add_argument("--firmware", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.self_test:
        fixtures()
        return
    require(args.iso and args.elf and args.output and args.firmware, "missing capture inputs")
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="m06-image-") as d:
        disk = Path(d) / "boot.iso"
        shutil.copyfile(args.iso, disk)
        embedded = Path(d) / "kernel.elf"
        subprocess.run(["xorriso", "-osirrox", "on", "-indev", disk, "-extract",
                        "/boot/embers.elf", embedded], check=True, timeout=30)
        require(embedded.read_bytes() == args.elf.read_bytes(), "ISO/ELF mismatch")
        manifest = dict(elf_sha256=digest(embedded.read_bytes()), iso_sha256=digest(disk.read_bytes()),
                        qemu=subprocess.check_output(["qemu-system-x86_64", "--version"], text=True),
                        cpu=args.cpu, ram=RAM, feature="default",
                        firmware_path=str(args.firmware.resolve()), firmware_sha256=digest(args.firmware.read_bytes()))
        (args.output / "image.json").write_text(json.dumps(manifest, indent=2))
        a, sa = capture(args, disk, args.output / "launch-a")
        b, sb = capture(args, disk, args.output / "launch-b")
        for serial, state in ((a, sb), (b, sa)):
            try:
                identity(state["launch"], serial, state)
            except ValueError as exc:
                require(str(exc) == "wrong launch", "unexpected replay rejection")
            else:
                raise AssertionError("cross-launch replay accepted")
        reports = [json.loads((args.output / launch / "inventory.json").read_text())
                   for launch in ("launch-a", "launch-b")]
        def layout(report):
            return [(row["va"], row["pa"], row["size"]) for row in report["leaves"]]
        control = dict(same_root=a["root"] == b["root"], identical_serial=a["bytes"] == b["bytes"],
                       same_leaf_layout=layout(reports[0]) == layout(reports[1]),
                       cross_launch_rejections=2)
        require(manifest["iso_sha256"] == digest(disk.read_bytes()), "ISO changed during captures")
        require(manifest["elf_sha256"] == digest(args.elf.read_bytes()), "ELF changed during captures")
        require(manifest["firmware_sha256"] == digest(args.firmware.read_bytes()), "firmware changed")
        shutil.copyfile(args.elf, args.output / "kernel.elf")
        (args.output / "controls.json").write_text(json.dumps(control))
        print(f"PASS: {control}; identity is trusted-host capture, not attestation")


if __name__ == "__main__":
    main()
