#!/usr/bin/env python3
"""Offline interval audit of the pinned #150 default captures; never an authority.

No QMP connection, guest reads/writes, synthesized candidate root or privileged
instructions. Reconstruct a *conditional minimum* stack window from exact
disassembly + two RSP observations; never infer total allocation or last use.
"""
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import uuid
import zipfile

HEAD = "f494eee52f2c050ae96cbe3af784cb30813ad0e7"
ELF = "80a96547350725d215f3e8fa28cbb8048012d5d38006496779980005771b86c3"
ARCHIVES = {
    "max-bios": "4f47cff9899a7d539d2ff7bed86b132bce5d7d62c582dd4354ffba2c5f73f6ee",
    "qemu64-bios": "4ed0288c7245b81154337cbeb758cbd73be0a7350fa3e0afa8dfe84e759cd466",
    "max-ovmf": "303fc9ff880122dbb2c2455a306ae9a73ab45c033b9c281e0281cd654d567055",
    "qemu64-ovmf": "dde259c7754fdee7d4bb73ebc0f97e88427dfc9f6a905f3fac8aa322d00e332c",
}
PAGE, RAM, U64 = 4096, 256 << 20, 1 << 64
ADDR = ((1 << 52) - 1) & -PAGE
PREFIX = "m06-inherited-capture/"


def demand(ok, why):
    if not ok:
        raise ValueError(why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def single(pattern, text):
    matches = re.findall(pattern, text, re.M)
    demand(len(matches) == 1, f"missing/duplicate {pattern}")
    return matches[0]


def overlap(a, b, c, d):
    return max(a, c) < min(b, d)


def decode(tables, root, bits, nxe):
    """Independent iterative raw-table decoder (no collector imports)."""
    demand(32 <= bits <= 52 and root in tables, "invalid root/width")
    queue = [(root, 4, 0, (), True, True, False)]
    seen, leaves, levels = set(), {}, {}
    visits = 0
    while queue:
        pa, level, va, ancestors, rw, user, nx = queue.pop()
        visits += 1
        demand(visits <= 32768 and pa not in ancestors and pa in tables
               and 0 < pa <= RAM-PAGE and pa % PAGE == 0, "bad table path")
        demand(levels.setdefault(pa, level) == level, "cross-level reuse")
        raw = tables[pa]
        demand(len(raw) == PAGE, "bad table size")
        seen.add(pa)
        path = ancestors + (pa,)
        shift = 12 + (level - 1) * 9
        for index, (word,) in enumerate(struct.iter_unpack("<Q", raw)):
            if not word & 1:
                continue
            field = word & ADDR
            demand(field < 1 << bits and (nxe or word >> 63 == 0), "PTE width/NXE")
            low = va + (index << shift)
            new_rw = rw and bool(word & 2)
            new_user = user and bool(word & 4)
            new_nx = nx or bool(word & (1 << 63))
            if level != 1 and not word & 128:
                queue.append((field, level - 1, low, path, new_rw, new_user, new_nx))
                continue
            demand(level != 4, "PML4 PS")
            size = 1 << shift
            if level != 1:
                demand(field & (size-1) & ~(1 << 12) == 0, "huge alignment")
            physical = field & -size
            canonical = low if low < 1 << 47 else low + U64 - (1 << 48)
            row = (canonical, physical, size, new_rw, new_user, new_nx, word, path)
            demand(canonical not in leaves and len(leaves) < 32768, "duplicate/leaf budget")
            leaves[canonical] = row
    demand(seen == set(tables), "extra unreachable table file")
    return sorted(leaves.values())


def report_leaves(report):
    return sorted((x["va"], x["pa"], x["size"], x["rw"], x["user"], x["nx"],
                   x["raw"], tuple(x["path"])) for x in report["leaves"])


def by_va(leaves, va, length):
    hits = [x for x in leaves if x[0] <= va and va+length <= x[0]+x[2]]
    demand(len(hits) == 1, "missing/ambiguous complete interval translation")
    return hits[0]


def map_kind(regions, pa, length):
    overlaps = [r for r in regions if overlap(pa, pa+length, r["base"], r["base"]+r["length"])]
    return tuple(r["kind"] for r in overlaps
                 if r["base"] <= pa and pa+length <= r["base"]+r["length"]) if len(overlaps) == 1 else ()


def physical_aliases(leaves, pa, size):
    return [(va+max(pa-phys, 0), rw, user, nx)
            for va, phys, length, rw, user, nx, *_ in leaves
            if overlap(pa, pa+size, phys, phys+length)]


def exact_instructions(elf):
    """Re-disassemble the exact pinned bytes; refuse if expected ABI differs."""
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "kernel.elf"
        p.write_bytes(elf)
        dis = subprocess.check_output(["objdump", "-d", "-C", "-M", "intel",
                                      "--no-show-raw-insn", p], text=True)
        syms = subprocess.check_output(["nm", "-n", "-S", "-C", p], text=True)
    ins = {int(addr, 16): " ".join(op.split()) for addr, op in
           re.findall(r"^([0-9a-f]+):\s+(.+)$", dis, re.M)}
    expected = {
        0xffffffff80000470: "push r15", 0xffffffff80000472: "push r14",
        0xffffffff80000474: "push r13", 0xffffffff80000476: "push r12",
        0xffffffff80000478: "push rbx", 0xffffffff80000479: "sub rsp,0xe40",
        0xffffffff80000b04: "mov rbx,rsp",
        0xffffffff80000ca0: "lea rdi,[rsp+0x20]",
        0xffffffff80000ca5: "call ffffffff80000e20 <embers_rust_kernel::check_boot_memory>",
        0xffffffff80000caa: "mov rdi,QWORD PTR [rsp+0x20]",
        0xffffffff80000caf: "mov rsi,QWORD PTR [rsp+0xe38]",
        0xffffffff80000cb7: "call ffffffff80000cc0 <embers_rust_kernel::run_kernel>",
        0xffffffff80000cc0: "push rax",
        0xffffffff80000d42: "cli", 0xffffffff80000d50: "hlt",
        0xffffffff80000d51: "jmp ffffffff80000d50 <embers_rust_kernel::run_kernel+0x90>",
    }
    demand(all(ins.get(a) == x for a, x in expected.items()), "exact ABI instruction mismatch")
    symbols = {}
    for line in syms.splitlines():
        cols = line.split(maxsplit=3)
        if len(cols) == 4:
            symbols[cols[3]] = (int(cols[0], 16), int(cols[1], 16))
    return symbols


def observe_window(leaves, report, regs, text, symbols):
    def reg(name):
        return int(single(r"\b"+name+r"=([0-9a-fA-F]+)\b", regs), 16)
    demand(reg("RIP") == 0xffffffff80000d51 and "HLT=1" in regs, "not exact READY halt")
    demand(reg("RFL") & (1 << 9) == 0 and "CPL=0" in regs, "unexpected CPU state")
    paused = reg("RSP")
    early = int(single(r"^PAGING: observed BSP RSP = (0x[0-9a-f]+)$", text), 16)
    direct = int(single(r"^ADDRESS: HHDM offset = (0x[0-9a-f]+)$", text), 16)
    demand(early == paused + 16 and reg("RBX") == early, "source/ABI RSP samples disagree")
    # Exact path assumes intact control flow and balanced returning calls
    # (see M06_RELEASE_CFG.md); the halt is not a trace of entry.
    entry = paused + 5*8 + 0xe40 + 8 + 8
    top = entry + 8
    base = top - 65536
    demand(top % PAGE == 0 and direct <= base < top < U64 and top-direct <= RAM,
           "unsupported/minimum window alignment")
    slot = (early+0x20, early+0xe40)
    demand(slot[1]-slot[0] == 3616 and base <= slot[0] < slot[1] <= entry,
           "aggregate return storage outside window")
    map_ = report["boot_map"]
    pool = report["initial_pool"]
    table_frames = {p for row in leaves for p in row[-1]}
    pages = []
    for va in range(base, top, PAGE):
        row = by_va(leaves, va, PAGE)
        pa = row[1] + va-row[0]
        demand(pa == va-direct and row[3] and not row[4], "stack backing/rights")
        demand(map_kind(map_, pa, PAGE) == (5,), "stack page not uniquely complete kind 5")
        demand(not overlap(pa, pa+PAGE, pool["base"], pool["end"]), "stack/pool overlap")
        demand(pa not in table_frames, "stack/table frame overlap")
        for name, intervals in report["roles"].items():
            if name.endswith("-rsp-point"):
                continue
            demand(not any(overlap(pa, pa+PAGE, x["pa"], x["pa"]+x["size"]) for x in intervals),
                   "stack/recorded static or loader role overlap")
        aliases = physical_aliases(leaves, pa, PAGE)
        pages.append((pa, row[2], len(aliases), row[5]))
    demand(len(pages) == 16, "wrong minimum coverage")
    for name in ("GDT", "IDT", "TSS"):
        sym = symbols["embers_rust_kernel::arch::"+name]
        pat = r"^"+name+r"=\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)" if name != "TSS" else r"^TR\s*=\s*[0-9a-fA-F]+\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)"
        addr, limit = (int(x,16) for x in single(pat, regs))
        demand((addr, limit+1) == sym, f"{name} register/ELF extent mismatch")
    return {"inferred_top": hex(top), "minimum_physical": [hex(base-direct), hex(top-direct)],
            "return_storage_physical": [hex(slot[0]-direct), hex(slot[1]-direct)],
            "stack_pages": len(pages), "stack_leaf_sizes": sorted(set(p[1] for p in pages)),
            "aliases_per_stack_page": sorted(set(p[2] for p in pages)),
            "stack_nx_chain": sorted(set(p[3] for p in pages)),
            "table_frames": len(table_frames),
            "table_aliases_per_frame": sorted(set(len(physical_aliases(leaves, p, PAGE)) for p in table_frames)),
            "table_kind5": sum(map_kind(map_, p, PAGE) == (5,) for p in table_frames),
            "table_pool_overlap": sum(overlap(p, p+PAGE, pool["base"], pool["end"]) for p in table_frames)}


def check_physical_reads(timeline, tables, metadata):
    """Match one recorded save to each retained byte record.

    The collector caches table pages, then records each metadata read in order.
    Repeated metadata intervals are allowed only with a matching saved record
    for every occurrence and identical overlapping bytes. A legacy pmemsave
    response contains no byte digest: this is consistency, not authentication.
    """
    def interval(pa, size):
        demand(type(pa) is int and type(size) is int and
               0 <= pa < RAM and 0 < size <= PAGE and pa + size <= RAM,
               "physical read interval")
        return pa, size

    expected_tables = set()
    observed_bytes = {}
    for pa, data in tables.items():
        interval(pa, PAGE)
        demand(pa % PAGE == 0 and isinstance(data, bytes) and len(data) == PAGE,
               "invalid saved table bytes")
        expected_tables.add((pa, PAGE))

    expected_metadata = []
    for row in metadata:
        demand(isinstance(row, dict) and set(row) == {"pa", "size", "hex"},
               "invalid saved metadata record")
        pa, size = interval(row["pa"], row["size"])
        demand(size < PAGE and isinstance(row["hex"], str) and
               re.fullmatch(r"[0-9a-fA-F]+", row["hex"]) is not None and
               len(row["hex"]) == 2 * size, "invalid saved metadata bytes")
        data = bytes.fromhex(row["hex"])
        for offset, value in enumerate(data):
            address = pa + offset
            page = address & -PAGE
            demand(page not in tables or tables[page][address-page] == value,
                   "contradictory saved bytes")
            demand(observed_bytes.setdefault(address, value) == value,
                   "contradictory saved bytes")
        expected_metadata.append((pa, size))

    demand(expected_tables, "missing saved table evidence")
    seen = set()
    metadata_index = 0
    for record in timeline:
        if record["execute"] != "pmemsave":
            continue
        demand(record.get("result") == {} and "error" not in record,
               "physical read unsuccessful")
        args = record.get("arguments")
        demand(isinstance(args, dict) and set(args) == {"val", "size", "filename"} and
               isinstance(args["filename"], str) and bool(args["filename"]),
               "physical read arguments")
        key = interval(args["val"], args["size"])
        if key[1] == PAGE:
            demand(metadata_index == 0, "physical read table order")
            demand(key not in seen, "duplicate table read")
            demand(key in expected_tables, "physical read address/size mismatch")
            seen.add(key)
        else:
            demand(seen == expected_tables, "missing table read evidence")
            demand(metadata_index < len(expected_metadata), "extra metadata read")
            demand(key == expected_metadata[metadata_index], "physical read address/size mismatch")
            metadata_index += 1
    demand(seen == expected_tables, "missing table read evidence")
    demand(metadata_index == len(expected_metadata), "missing metadata read evidence")


def check_metadata_inventory(report, metadata, *, pinned_historical=False):
    """Cross-check saved bytes against the declared metadata role order.

    The historical format omitted both HHDM reads; its static HHDM request
    role was still listed. Only the SHA-pinned historical archive path may
    request that limited inventory. Fresh acquisition remains strict.
    This is not a proof that the declared inventory is exhaustive (#171).
    """
    roles = report["roles"]
    names = [
        "embers_rust_kernel::boot_addresses::EXECUTABLE_ADDRESS_REQUEST",
        "executable-address-response",
        "embers_rust_kernel::boot_addresses::HHDM_REQUEST",
        "hhdm-response",
        "embers_rust_kernel::boot_memory::MEMORY_MAP_REQUEST",
        "memory-map-response", "memory-map-pointer-array",
    ]
    if pinned_historical:
        demand(names[2] in roles and roles[names[2]] and names[3] not in roles,
               "historical metadata schema mismatch")
        names = names[:2] + names[4:]
    regions = report["boot_map"]
    demand(0 < len(regions) <= 128, "invalid metadata map count")
    names.extend(f"memory-map-entry-{i}" for i in range(len(regions)))
    expected = []
    for name in names:
        demand(name in roles and roles[name], "missing metadata role evidence")
        expected.extend((row["pa"], row["size"]) for row in roles[name])
    demand([(row["pa"], row["size"]) for row in metadata] == expected,
           "metadata role/read mismatch")

    # Reassemble each role in virtual order; a role may cross a page and
    # its physical fragments need not be contiguous. The saved byte records
    # have already been checked against the successful read intervals.
    data, addresses = {}, {}
    index = 0
    for name in names:
        rows = roles[name]
        first = rows[0].get("va")
        demand(type(first) is int and 0 < first < U64 and first % 8 == 0,
               "metadata role virtual extent")
        end = first
        for row in rows:
            demand(row.get("va") == end and type(row["size"]) is int and
                   0 < row["size"] <= PAGE and end + row["size"] <= U64,
                   "metadata role virtual extent")
            end += row["size"]
        count = len(rows)
        data[name] = b"".join(bytes.fromhex(row["hex"]) for row in metadata[index:index+count])
        demand(len(data[name]) == end - first, "metadata role byte extent")
        addresses[name] = first
        index += count

    def words(*values):
        demand(all(type(v) is int and 0 <= v < U64 for v in values),
               "invalid metadata word")
        return struct.pack(f"<{len(values)}Q", *values)

    # Exact revision-zero repr(C) layouts in boot_addresses.rs and
    # boot_memory.rs. Compare against declared roles/report, not against
    # another version of the mutated bytes. This cannot authenticate
    # the pointer targets or establish completeness of the role list.
    def request(name, feature_id, target):
        demand(data[name] == words(0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                                   *feature_id, 0, addresses[target]),
               "metadata request ABI/pointer mismatch")

    request("embers_rust_kernel::boot_addresses::EXECUTABLE_ADDRESS_REQUEST",
            (0x71ba76863cc55f63, 0xb2644a48c516a487), "executable-address-response")
    demand(data["executable-address-response"] ==
           words(0, report.get("physical_base"), report.get("virtual_base")),
           "metadata executable response mismatch")
    if not pinned_historical:
        request("embers_rust_kernel::boot_addresses::HHDM_REQUEST",
                (0x48dcf1cb8ad2b852, 0x63984e959a98244b), "hhdm-response")
        demand(data["hhdm-response"] == words(0, report.get("hhdm_offset")),
               "metadata HHDM response mismatch")
    request("embers_rust_kernel::boot_memory::MEMORY_MAP_REQUEST",
            (0x67cf3d9d378a806f, 0xe304acdfc50c3c62), "memory-map-response")
    demand(data["memory-map-response"] ==
           words(0, len(regions), addresses["memory-map-pointer-array"]),
           "metadata map response mismatch")
    demand(data["memory-map-pointer-array"] ==
           words(*(addresses[f"memory-map-entry-{i}"] for i in range(len(regions)))),
           "metadata map pointer array mismatch")
    for i, region in enumerate(regions):
        demand(data[f"memory-map-entry-{i}"] ==
               words(region["base"], region["length"], region["kind"]),
               "metadata map bytes mismatch")


def saved_reads(names, read, prefix):
    """Load the saved byte records without interpreting transcript filenames."""
    table_prefix = prefix + "tables/"
    tables = {}
    for name in names:
        if not name.startswith(table_prefix) or not name.endswith(".bin"):
            continue
        stem = name[len(table_prefix):]
        demand(re.fullmatch(r"[0-9a-f]{16}\.bin", stem) is not None,
               "invalid saved table filename")
        pa = int(stem[:-4], 16)
        demand(pa not in tables, "duplicate saved table")
        tables[pa] = read(name)
    metadata_name = prefix + "metadata-reads.jsonl"
    demand(metadata_name in names, "missing saved metadata evidence")
    metadata = [json.loads(line) for line in read(metadata_name).splitlines()]
    demand(metadata, "missing saved metadata evidence")
    return tables, metadata


def check_acquisition(timeline, report, regs, rawserial, tables, metadata):
    """Validate the recorded collector protocol, not authenticate the observer."""
    demand([x["sequence"] for x in timeline] == list(range(1, len(timeline)+1)),
           "QMP order")
    commands = [x["execute"] for x in timeline]
    # The collector drains serial until READY, stops, drains once more, then
    # brackets all physical reads between matching paused register samples.
    ring_end = 1
    while ring_end < len(commands) and commands[ring_end] == "ringbuf-read":
        ring_end += 1
    prefix = ["query-uuid"] + ["ringbuf-read"] * (ring_end-1)
    prefix += ["stop", "query-status", "ringbuf-read", "query-uuid",
               "human-monitor-command"]
    suffix = ["query-status", "query-uuid", "human-monitor-command"]
    reads = len(commands) - len(prefix) - len(suffix)
    demand(ring_end > 1 and reads > 0 and
           commands == prefix + ["pmemsave"] * reads + suffix,
           "QMP acquisition order/presence")
    # A collector record represents a successful response only. A retained
    # result plus an error is contradictory, including for the pause/identity
    # samples that bracket physical reads. Keep the read-specific rejection.
    demand(all("error" not in x and "result" in x for x in timeline
               if x["execute"] != "pmemsave"), "QMP acquisition response unsuccessful")
    demand(timeline[ring_end]["result"] == {}, "QMP stop response")
    demand(all(isinstance(x["result"], dict) and x["result"].get("running") is False
               and x["result"].get("status") == "paused" for x in timeline
               if x["execute"] == "query-status"), "pause mismatch")
    demand(all(x["arguments"] == {"command-line": "info registers"} and
               x["result"] == regs for x in timeline
               if x["execute"] == "human-monitor-command"), "register mismatch")
    uuids = [x["result"]["UUID"] for x in timeline if x["execute"] == "query-uuid"]
    demand(uuid.UUID(report["launch"]).int and set(uuids) == {report["launch"]},
           "QMP UUID")
    demand(report["serial_sequence"] == ring_end+3 and
           report["snapshot_sequence"] == len(timeline), "QMP envelope sequence")
    # This exact collector reads its one bootserial device in base64 with
    # the fixed 1 MiB request limit, before AND after stop. A matching serial
    # digest alone does not justify a contradictory command description.
    # Do not infer continuous channel history or absence of data loss.
    chunks = [x for x in timeline if x["execute"] == "ringbuf-read"]
    for row in chunks:
        args = row.get("arguments")
        demand(isinstance(args, dict) and type(args.get("size")) is int and
               args == dict(device="bootserial", size=1 << 20, format="base64"),
               "QMP ringbuf arguments")
    demand(b"".join(base64.b64decode(x["result"], validate=True) for x in chunks) == rawserial
           and sha(rawserial) == report["serial_sha256"], "serial mismatch")
    demand(type(report["tables"]) is int and report["tables"] == len(tables),
           "saved table count mismatch")
    check_physical_reads(timeline, tables, metadata)


def acquisition_self_test():
    from copy import deepcopy

    launch = "b22b3117-04cd-41cf-bf05-a5d325488e0f"
    regs, serial = "fixture registers", b"fixture serial"
    ring_args = dict(device="bootserial", size=1048576, format="base64")
    records = [
        ("query-uuid", None, {"UUID": launch}),
        ("ringbuf-read", ring_args, base64.b64encode(serial).decode()),
        ("stop", None, {}),
        ("query-status", None, {"running": False, "status": "paused"}),
        ("ringbuf-read", ring_args, ""),
        ("query-uuid", None, {"UUID": launch}),
        ("human-monitor-command", {"command-line": "info registers"}, regs),
        ("pmemsave", {"val": PAGE, "size": PAGE, "filename": "read.bin"}, {}),
        ("query-status", None, {"running": False, "status": "paused"}),
        ("query-uuid", None, {"UUID": launch}),
        ("human-monitor-command", {"command-line": "info registers"}, regs),
    ]

    def timeline(rows):
        return [dict(sequence=i, execute=command, arguments=args, result=result)
                for i, (command, args, result) in enumerate(rows, 1)]

    def report(rows):
        # Keep remaining identity/sequence fields coherent for structural
        # mutations, so the correct rule must reject them.
        return dict(launch=launch, tables=1, serial_sha256=sha(serial),
                    serial_sequence=max(i for i, row in enumerate(rows, 1)
                                        if row[0] == "ringbuf-read"),
                    snapshot_sequence=len(rows))

    tables = {PAGE: bytes(PAGE)}
    check_acquisition(timeline(records), report(records), regs, serial, tables, [])
    extra = records[:2] + [("ringbuf-read", ring_args, "")] + records[2:]
    check_acquisition(timeline(extra), report(extra), regs, serial, tables, [])
    controls = [
        (records[:i] + records[i+1:], "QMP acquisition order/presence")
        for i in (2, 3, 6, 7, 8, 10)
    ]
    controls += [
        (records[:3] + [records[3]] + records[3:], "QMP acquisition order/presence"),
        (records[:6] + [records[7], records[6]] + records[8:], "QMP acquisition order/presence"),
        (records[:8] + [("cont", None, {})] + records[8:], "QMP acquisition order/presence"),
        (records[:2] + [("stop", None, None)] + records[3:], "QMP stop response"),
        (records[:3] + [("query-status", None, {"running": True})] + records[4:], "pause mismatch"),
        (records[:8] + [("query-status", None, {"running": 0})] + records[9:], "pause mismatch"),
        (records[:6] + [("human-monitor-command", {"command-line": "info cpus"}, regs)]
         + records[7:], "register mismatch"),
        (records[:-1] + [("human-monitor-command", {"command-line": "info registers"}, "changed")],
         "register mismatch"),
        (records[:9] + [("query-uuid", None, {"UUID": "other"})] + records[10:], "QMP UUID"),
    ]

    def reject(rows, envelope, reason):
        try:
            check_acquisition(rows, envelope, regs, serial, tables, [])
        except ValueError as exc:
            demand(str(exc) == reason, f"wrong rejection: {exc}")
        else:
            raise AssertionError(f"negative acquisition control accepted: {reason}")

    for rows, reason in controls:
        reject(timeline(deepcopy(rows)), report(rows), reason)
    reject(timeline(records), dict(report(records), serial_sequence=4), "QMP envelope sequence")
    reject(timeline(records), dict(report(records), snapshot_sequence=10), "QMP envelope sequence")
    reject(timeline(records), dict(report(records), serial_sha256="wrong"), "serial mismatch")
    bad_order = timeline(records)
    bad_order[1]["sequence"] = 1
    reject(bad_order, report(records), "QMP order")
    reject(timeline(records[:3] + [
        ("query-status", None, {"running": False, "status": "shutdown"})
    ] + records[4:]), report(records), "pause mismatch")
    # A plausible success payload must not conceal a failed command.
    for command in ("stop", "query-status", "query-uuid",
                    "human-monitor-command", "ringbuf-read"):
        contradictory = timeline(records)
        next(row for row in contradictory if row["execute"] == command)["error"] = {
            "class": "GenericError", "desc": "fixture failure"}
        reject(contradictory, report(records), "QMP acquisition response unsuccessful")
    missing_result = timeline(records)
    del missing_result[3]["result"]
    reject(missing_result, report(records), "QMP acquisition response unsuccessful")
    # Keep the returned bytes, their digest and the command sequence intact.
    # The device, encoding and exact collector request size are independent
    # invariants of both the draining phase and the post-stop read.
    wrong_args = (
        dict(ring_args, device="other-device"),
        dict(ring_args, format="utf8"),
        dict(ring_args, size=1048575),
        dict(ring_args, size=1048576.0),
        dict(ring_args, extra=True),
        {k: v for k, v in ring_args.items() if k != "format"},
        None,
    )
    for i in (1, 4):
        for args in wrong_args:
            rows = timeline(records)
            rows[i]["arguments"] = args
            reject(rows, report(records), "QMP ringbuf arguments")
    print(f"QMP acquisition controls: 2 positive, {len(controls)+11+2*len(wrong_args)} rejected")
    physical_read_self_test()


def physical_read_self_test():
    from copy import deepcopy

    tables = {PAGE: bytes(PAGE), 2 * PAGE: bytes(PAGE)}
    metadata = [dict(pa=3*PAGE, size=2, hex="0102"),
                dict(pa=3*PAGE, size=2, hex="0102")]
    def save(pa, size):
        return dict(execute="pmemsave", arguments=dict(val=pa, size=size,
                    filename="read.bin"), result={})
    rows = [save(PAGE, PAGE), save(2*PAGE, PAGE), save(3*PAGE, 2), save(3*PAGE, 2)]
    check_physical_reads(rows, tables, metadata)
    check_physical_reads(rows[:-1], tables, metadata[:-1])

    def reject(records, saved_tables, saved_metadata, reason):
        try:
            check_physical_reads(records, saved_tables, saved_metadata)
        except ValueError as exc:
            demand(str(exc) == reason, f"wrong physical read rejection: {exc}")
        else:
            raise AssertionError(f"physical read control accepted: {reason}")

    shifted = deepcopy(rows)
    shifted[1]["arguments"]["val"] += PAGE
    reject(shifted, tables, metadata, "physical read address/size mismatch")
    wrong_size = deepcopy(rows)
    wrong_size[-1]["arguments"]["size"] = 1
    reject(wrong_size, tables, metadata, "physical read address/size mismatch")
    failed = deepcopy(rows)
    failed[0]["result"] = {"error": "failed"}
    reject(failed, tables, metadata, "physical read unsuccessful")
    reject(rows[1:], tables, metadata, "missing table read evidence")
    reject(rows[:-1], tables, metadata, "missing metadata read evidence")
    reject(rows + [rows[-1]], tables, metadata, "extra metadata read")
    reject(rows[:1] + rows, tables, metadata, "duplicate table read")
    reject(rows, {PAGE: b"", 2*PAGE: bytes(PAGE)}, metadata, "invalid saved table bytes")
    reject(rows, tables, metadata[:1] + [dict(metadata[1], hex="ff02")],
           "contradictory saved bytes")
    reject(rows, tables, metadata[:1] + [dict(metadata[1], hex="01")],
           "invalid saved metadata bytes")
    print("Physical read controls: 2 positive, 10 rejected")
    # A transcript plus duplicated saved row still conflicts with the role list;
    # a paired omission is likewise incomplete relative to that list.
    names = [
        "embers_rust_kernel::boot_addresses::EXECUTABLE_ADDRESS_REQUEST",
        "executable-address-response",
        "embers_rust_kernel::boot_addresses::HHDM_REQUEST",
        "hhdm-response",
        "embers_rust_kernel::boot_memory::MEMORY_MAP_REQUEST",
        "memory-map-response", "memory-map-pointer-array", "memory-map-entry-0",
    ]
    va = 0xffff800000000000
    physical, virtual = 0x100000, 0xffffffff80000000
    payloads = [
        struct.pack("<6Q", 0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                    0x71ba76863cc55f63, 0xb2644a48c516a487, 0, va+5*PAGE),
        struct.pack("<3Q", 0, physical, virtual),
        struct.pack("<6Q", 0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                    0x48dcf1cb8ad2b852, 0x63984e959a98244b, 0, va+7*PAGE),
        struct.pack("<2Q", 0, va),
        struct.pack("<6Q", 0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                    0x67cf3d9d378a806f, 0xe304acdfc50c3c62, 0, va+9*PAGE),
        struct.pack("<3Q", 0, 1, va+10*PAGE),
        struct.pack("<Q", va+11*PAGE),
        struct.pack("<3Q", PAGE, PAGE, 5),
    ]
    roles = {name: [dict(va=va+(i+4)*PAGE, pa=(i+4)*PAGE, size=len(payload))]
             for i, (name, payload) in enumerate(zip(names, payloads))}
    report = dict(roles=roles, boot_map=[dict(base=PAGE, length=PAGE, kind=5)],
                  physical_base=physical, virtual_base=virtual, hhdm_offset=va)
    saved = [dict(pa=roles[name][0]["pa"], size=len(payload), hex=payload.hex())
             for name, payload in zip(names, payloads)]
    check_metadata_inventory(report, saved)
    for changed, reason in (
        (saved[:-1], "metadata role/read mismatch"),
        (saved + [saved[-1]], "metadata role/read mismatch"),
        (saved[:-1] + [dict(saved[-1], hex=bytes(24).hex())],
         "metadata map bytes mismatch"),
    ):
        try:
            check_metadata_inventory(report, changed)
        except ValueError as exc:
            demand(str(exc) == reason, f"wrong metadata rejection: {exc}")
        else:
            raise AssertionError(f"metadata inventory control accepted: {reason}")
    # Pinned legacy format has the static HHDM request mapping but no saved
    # HHDM request/response read records. Never infer this profile from absence.
    legacy_roles = dict(roles)
    del legacy_roles["hhdm-response"]
    legacy = dict(report, roles=legacy_roles)
    legacy_saved = saved[:2] + saved[4:]
    check_metadata_inventory(legacy, legacy_saved, pinned_historical=True)
    for envelope, rows, old, reason in (
        (legacy, legacy_saved, False, "missing metadata role evidence"),
        (report, saved, True, "historical metadata schema mismatch"),
        (legacy, legacy_saved[:-1], True, "metadata role/read mismatch"),
        (legacy, saved, True, "metadata role/read mismatch"),
    ):
        try:
            check_metadata_inventory(envelope, rows, pinned_historical=old)
        except ValueError as exc:
            demand(str(exc) == reason, f"wrong historical metadata rejection: {exc}")
        else:
            raise AssertionError(f"historical metadata control accepted: {reason}")
    # Independent in-memory word mutations: each leaves all read intervals
    # and other metadata intact, exactly the fail-open class from archive replay.
    def mutate(index, offset, value):
        changed = deepcopy(saved)
        payload = bytearray.fromhex(changed[index]["hex"])
        struct.pack_into("<Q", payload, offset, value)
        changed[index]["hex"] = payload.hex()
        return changed

    controls = (
        (1, 8, physical+PAGE, "metadata executable response mismatch"),
        (1, 16, virtual+PAGE, "metadata executable response mismatch"),
        (1, 0, 1, "metadata executable response mismatch"),
        (3, 8, va+PAGE, "metadata HHDM response mismatch"),
        (3, 0, 1, "metadata HHDM response mismatch"),
        (5, 8, 2, "metadata map response mismatch"),
        (5, 16, va+12*PAGE, "metadata map response mismatch"),
        (0, 40, 0, "metadata request ABI/pointer mismatch"),
        (0, 0, 0, "metadata request ABI/pointer mismatch"),
        (2, 40, 0, "metadata request ABI/pointer mismatch"),
        (4, 40, 0, "metadata request ABI/pointer mismatch"),
        (6, 0, 0, "metadata map pointer array mismatch"),
    )
    def rejected(envelope, records, reason, old=False):
        try:
            check_metadata_inventory(envelope, records, pinned_historical=old)
        except ValueError as exc:
            demand(str(exc) == reason, f"wrong metadata rejection: {exc}")
        else:
            raise AssertionError(f"metadata control accepted: {reason}")

    for i, offset, value, reason in controls:
        rejected(report, mutate(i, offset, value), reason)
    bad = mutate(1, 8, physical+PAGE)
    rejected(legacy, bad[:2] + bad[4:], "metadata executable response mismatch", True)

    # The virtual response crosses a page, but backing fragments are
    # deliberately disjoint. The pointer is a VA, never compared to PA.
    split = deepcopy(report)
    address = va + 20*PAGE - 8
    split["roles"][names[1]] = [
        dict(va=address, pa=20*PAGE-8, size=8),
        dict(va=address+8, pa=30*PAGE, size=16),
    ]
    rows = mutate(0, 40, address)
    rows[1:2] = [dict(pa=20*PAGE-8, size=8, hex=payloads[1][:8].hex()),
                 dict(pa=30*PAGE, size=16, hex=payloads[1][8:].hex())]
    check_metadata_inventory(split, rows)
    gap = deepcopy(split)
    gap["roles"][names[1]][1]["va"] += 8
    rejected(gap, rows, "metadata role virtual extent")
    # Distinct map entries cannot be swapped merely because the count
    # and all per-entry saved bytes still match the declared map.
    multiple = deepcopy(report)
    multiple["boot_map"].append(dict(base=2*PAGE, length=PAGE, kind=0))
    multiple["roles"]["memory-map-entry-1"] = [
        dict(va=va+12*PAGE, pa=12*PAGE, size=24)]
    multiple["roles"][names[6]][0]["size"] = 16
    sequence = mutate(5, 8, 2)
    sequence[6] = dict(pa=10*PAGE, size=16,
                       hex=struct.pack("<2Q", va+11*PAGE, va+12*PAGE).hex())
    sequence.append(dict(pa=12*PAGE, size=24,
                         hex=struct.pack("<3Q", 2*PAGE, PAGE, 0).hex()))
    check_metadata_inventory(multiple, sequence)
    swapped = deepcopy(sequence)
    swapped[6]["hex"] = struct.pack("<2Q", va+12*PAGE, va+11*PAGE).hex()
    rejected(multiple, swapped, "metadata map pointer array mismatch")
    print(f"Metadata inventory controls: 4 positive, {7+len(controls)+3} rejected")



def check_launch(z, label, symbols):
    """Called only after the historical ZIP and exact ELF pins are verified."""
    prefix = PREFIX + label + "/"
    r = json.loads(z.read(prefix+"inventory.json"))
    regs = z.read(prefix+"registers.txt").decode("ascii")
    rawserial = z.read(prefix+"serial.bin")
    text = rawserial.decode("ascii").replace("\r\n","\n")
    timeline = [json.loads(x) for x in z.read(prefix+"qmp.jsonl").splitlines()]
    tables, metadata = saved_reads(z.namelist(), z.read, prefix)
    check_acquisition(timeline, r, regs, rawserial, tables, metadata)
    check_metadata_inventory(r, metadata, pinned_historical=True)
    demand(int(single(r"\bCR3=([0-9a-fA-F]+)", regs),16) == r["cr3"] ==
           int(single(r"^PAGING: inherited CR3 raw = (0x[0-9a-f]+)$",text),16), "CR3 mismatch")
    nxe = bool(int(single(r"\bEFER=([0-9a-fA-F]+)", regs),16) & (1<<11))
    leaves = decode(tables, r["cr3"] & ADDR, r["physical_bits"], nxe)
    demand(leaves == report_leaves(r) and len(tables) == r["tables"], "recorded/raw leaf mismatch")
    result = observe_window(leaves,r,regs,text,symbols)
    result["metadata_evidence"] = "pinned historical: HHDM read bytes unavailable"
    # Audit every listed role's backing and physical aliases (not proof the role list is complete).
    count = 0
    for rows in r["roles"].values():
        for x in rows:
            leaf = by_va(leaves,x["va"],x["size"])
            demand((leaf[1]+x["va"]-leaf[0],leaf[3],leaf[4],leaf[5]) ==
                   (x["pa"],x["rw"],x["user"],x["nx"]), "role translation mismatch")
            demand(sorted(a[0] for a in physical_aliases(leaves,x["pa"],x["size"])) ==
                   sorted(x["aliases"]), "role alias mismatch")
            count += 1
    result["role_intervals"] = count
    result["load_intervals_with_supervisor_rw_nx_clear_alternate"] = sum(
        any(a != x["va"] and rw and not user and not nx
            for a,rw,user,nx in physical_aliases(leaves,x["pa"],x["size"]))
        for name,rows in r["roles"].items() if name.startswith("LOAD-") for x in rows)
    remaining = int(single(r"^MEMORY: remaining pages in selected span = (0x[0-9a-f]+)$",text),16)
    result["initial_pool_pages"] = r["initial_pool"]["pages"]
    result["reported_remaining_pages"] = remaining
    result["leaf_counts"] = dict(Counter(x[2] for x in leaves))
    # Targeted hostile-input controls against the captured data, not the guest.
    failures = 0
    def rejected(fn):
        nonlocal failures
        try:
            fn()
        except ValueError:
            failures += 1
        else:
            raise AssertionError("negative control accepted")
    rejected(lambda: observe_window(leaves,r,regs.replace("RIP=ffffffff80000d51","RIP=ffffffff80000d50"),text,symbols))
    rejected(lambda: observe_window(leaves,r,regs,text.replace("PAGING: observed BSP RSP = ","PAGING: invalid BSP RSP = "),symbols))
    pa = int(result["minimum_physical"][0],16)
    direct = int(single(r"^ADDRESS: HHDM offset = (0x[0-9a-f]+)$",text),16)
    interior = by_va(leaves,direct+pa+PAGE*8,PAGE)
    rejected(lambda: observe_window([x for x in leaves if x!=interior],r,regs,text,symbols))
    # One interior page or huge leaf has an incorrect effective permission.
    rejected(lambda: observe_window([x[:3]+(False,)+x[4:] if x==interior else x for x in leaves],r,regs,text,symbols))
    wrong = dict(r, initial_pool=dict(base=pa,end=pa+PAGE,pages=1))
    rejected(lambda: observe_window(leaves,wrong,regs,text,symbols))
    wrong = dict(r,boot_map=[dict(x) for x in r["boot_map"]])
    for x in wrong["boot_map"]:
        if x["base"] <= pa < x["base"]+x["length"]:
            x["kind"] = 0
    rejected(lambda: observe_window(leaves,wrong,regs,text,symbols))
    rejected(lambda: observe_window([x[:1]+(x[1]+PAGE,)+x[2:] if x==interior else x for x in leaves],r,regs,text,symbols))
    # A descriptor that stops inside the very first frame cannot classify it.
    wrong = dict(r,boot_map=[dict(x) for x in r["boot_map"]])
    for x in wrong["boot_map"]:
        if x["base"] <= pa < x["base"]+x["length"]:
            x["length"] = pa+PAGE-1-x["base"]
    rejected(lambda: observe_window(leaves,wrong,regs,text,symbols))
    wrong = dict(r,roles=dict(r["roles"],synthetic_owner=[dict(pa=pa+PAGE,size=1)]))
    rejected(lambda: observe_window(leaves,wrong,regs,text,symbols))
    rejected(lambda: decode({p:b for p,b in tables.items() if p!=r["cr3"]},r["cr3"],r["physical_bits"],nxe))
    result["negative_controls"] = failures
    return result,r,rawserial


def main():
    p = argparse.ArgumentParser()
    p.add_argument("archives", nargs="?", type=Path, help="directory of the four exact Actions artifact ZIPs")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--acquisition-dir", type=Path,
                       help="check only transcript acquisition for two fresh launches")
    args = p.parse_args()
    if args.archives is not None and (args.self_test or args.acquisition_dir is not None):
        p.error("archives cannot be combined with other modes")
    if args.self_test:
        acquisition_self_test()
        return
    if args.acquisition_dir is not None:
        for label in ("launch-a", "launch-b"):
            path = args.acquisition_dir / label
            timeline = [json.loads(x) for x in (path / "qmp.jsonl").read_bytes().splitlines()]
            report = json.loads((path / "inventory.json").read_bytes())
            regs = (path / "registers.txt").read_bytes().decode("ascii")
            serial = (path / "serial.bin").read_bytes()
            names = [f.relative_to(path).as_posix() for f in path.rglob("*") if f.is_file()]
            tables, metadata = saved_reads(names, lambda n: (path / n).read_bytes(), "")
            check_acquisition(timeline, report, regs, serial, tables, metadata)
            check_metadata_inventory(report, metadata)
            print(f"{label}: acquisition transcript validated (not ownership or stack extent)")
        return
    if args.archives is None:
        p.error("archives required unless --self-test or --acquisition-dir")
    for lane,digest in sorted(ARCHIVES.items()):
        archive = args.archives / ("m06-inherited-"+lane+".zip")
        demand(sha(archive.read_bytes()) == digest, "archive SHA256 mismatch")
        with zipfile.ZipFile(archive) as z:
            demand(len(z.namelist()) == len(set(z.namelist())), "duplicate archive member")
            demand("commit="+HEAD in z.read("m06-capture-build.txt").decode(), "wrong source")
            image = json.loads(z.read(PREFIX+"image.json"))
            elf = z.read(PREFIX+"kernel.elf")
            demand(sha(elf) == ELF == image["elf_sha256"], "wrong exact ELF")
            symbols = exact_instructions(elf)
            a,ra,sa = check_launch(z,"launch-a",symbols)
            b,rb,sb = check_launch(z,"launch-b",symbols)
            demand(ra["launch"] != rb["launch"] and sa == sb and ra["cr3"] == rb["cr3"]
                   and report_leaves(ra) == report_leaves(rb), "same-layout control premise differs")
            controls=json.loads(z.read(PREFIX+"controls.json"))
            demand(controls["cross_launch_rejections"]==2 and controls["same_root"]
                   and controls["same_leaf_layout"] and controls["identical_serial"], "capture control not recorded")
            print(lane, "launch-a",json.dumps(a,sort_keys=True))
            print(lane, "launch-b",json.dumps(b,sort_keys=True))


if __name__ == "__main__":
    main()
