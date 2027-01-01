#!/usr/bin/env python3
"""Independent host-only reference for #169 physical W^X conflicts.

Use decoded effective page-chain permissions, assuming four-level supervisor
paging, CR0.WP=1 and no additional access-control modes. An inherited conflict
is an observation, not proof that physical bytes are writable in hardware.
No candidate construction, activation, guest access or runtime authority.
"""
import argparse
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import zipfile

from m06_retained_bounds import ADDR, PAGE, RAM, decode, demand, report_leaves


def conflicts(leaves):
    """Sweep half-open physical intervals; bound output, not counted bytes.

    Every physical byte covered by at least one writable and one executable
    mapping counts once, including one directly W+X mapping. Distinguish
    bytes with two distinct conflicting mappings; retain up to four witnesses of each class.
    """
    events = defaultdict(list)
    leaves = sorted(leaves)
    for index, (_, pa, size, rw, _, nx, *_) in enumerate(leaves):
        demand(size in (PAGE, 1 << 21, 1 << 30) and 0 <= pa < 1 << 52 and
               pa % size == 0 and pa + size <= 1 << 52, "invalid physical leaf")
        for kind, enabled in (("w", rw), ("x", not nx)):
            if enabled:
                events[pa].append((kind, index, True))
                events[pa+size].append((kind, index, False))
    active = {"w": set(), "x": set()}
    previous = None
    total = distinct = 0
    witnesses = []
    for position, changes in sorted(events.items()):
        w, x = active["w"], active["x"]
        if previous is not None and position > previous and w and x:
            separate = len(w) > 1 or len(x) > 1 or w != x
            total += position-previous
            distinct += (position-previous) if separate else 0
            if sum(witness["distinct"] == separate for witness in witnesses) < 4:
                wi, xi = min(w), min(x)
                if wi == xi and separate:
                    if len(x) > 1:
                        xi = min(x - {wi})
                    else:
                        wi = min(w - {xi})
                def mapping(i):
                    va, pa, size, rw, user, nx, raw, path = leaves[i]
                    return dict(va=hex(va + previous-pa), leaf_size=size,
                                rw=rw, user=user, nx=nx, raw=hex(raw),
                                path=[hex(p) for p in path])
                witnesses.append(dict(start=hex(previous), end_exclusive=hex(position),
                                      distinct=separate, writable=mapping(wi),
                                      executable=mapping(xi)))
        for kind, index, entering in changes:
            if entering:
                active[kind].add(index)
            else:
                active[kind].remove(index)
        previous = position
    demand(not any(active.values()), "unbalanced interval sweep")
    return dict(conflict_bytes=total, distinct_alias_bytes=distinct, witnesses=witnesses)


def archived(path, archive_sha, elf_sha):
    raw = path.read_bytes()
    demand(hashlib.sha256(raw).hexdigest() == archive_sha, "archive digest mismatch")
    prefix = "m06-inherited-capture/"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        demand(len(set(names)) == len(names), "duplicate archive path")
        demand(hashlib.sha256(z.read(prefix+"kernel.elf")).hexdigest() == elf_sha,
               "ELF digest mismatch")
        image = json.loads(z.read(prefix+"image.json"))
        demand(image["elf_sha256"] == elf_sha and image["feature"] == "default" and
               image["ram"] == RAM, "image metadata mismatch")
        for launch in ("launch-a", "launch-b"):
            base = prefix+launch+"/"
            report = json.loads(z.read(base+"inventory.json"))
            regs = z.read(base+"registers.txt").decode("ascii")
            def reg(name):
                hits = re.findall(r"\b"+name+r"=([0-9a-fA-F]+)\b", regs)
                demand(len(hits) == 1, f"missing/ambiguous register {name}")
                return int(hits[0], 16)
            demand(reg("CR3") == report["cr3"] and reg("CR0") & (1 << 16) and
                   reg("CR4") == (1 << 5) and bool(reg("EFER") & (1 << 11)),
                   "unsupported CPU controls/root")
            tables = {}
            for name in names:
                if name.startswith(base+"tables/") and name.endswith(".bin"):
                    stem = name[len(base+"tables/"):]
                    demand(re.fullmatch(r"[0-9a-f]{16}\.bin", stem), "invalid table name")
                    tables[int(stem[:-4],16)] = z.read(name)
            leaves = decode(tables, reg("CR3") & ADDR, report["physical_bits"], True)
            demand(leaves == report_leaves(report) and len(tables) == report["tables"],
                   "recorded/raw leaf mismatch")
            print(json.dumps(dict(launch=launch, interpretation="inherited observation only",
                                  **conflicts(leaves)), sort_keys=True))


def self_test():
    def row(va, pa, size=PAGE, rw=False, nx=False):
        return va, pa, size, rw, False, nx, 1, ()
    rx = row(0, 0x200000)
    rw_nx = row(PAGE, 0x200000, rw=True, nx=True)
    ro_nx = row(PAGE, 0x200000, nx=True)
    cases = [
        ([rx,rw_nx], PAGE, PAGE),
        ([rx,ro_nx], 0, 0),
        ([rx,row(PAGE,0x201000,rw=True,nx=True)], 0, 0),
        ([row(0,0x200000,1<<21,rw=True,nx=True),row(1<<30,0x201000)], PAGE, PAGE),
        ([row(0,0x200000,rw=True)], PAGE, 0),
        ([rx,rw_nx,row(2*PAGE,0x200000,rw=True,nx=True)], PAGE, PAGE),
    ]
    for rows, total, distinct in cases:
        result = conflicts(rows)
        demand((result["conflict_bytes"], result["distinct_alias_bytes"]) ==
               (total, distinct), "wrong physical overlap result")
    # Same PT via two distinct upper paths, one suppressed by ancestor RW.
    pages = {p: bytearray(PAGE) for p in (PAGE,2*PAGE,3*PAGE,4*PAGE)}
    def put(p, i, word):
        struct.pack_into("<Q", pages[p], i*8, word)
    nx = 1<<63
    put(PAGE,0,2*PAGE|1)
    put(PAGE,1,2*PAGE|3|nx)
    put(2*PAGE,0,3*PAGE|3)
    put(3*PAGE,0,4*PAGE|3)
    put(4*PAGE,0,0x200000|3)
    def decoded():
        return decode({p:bytes(buf) for p,buf in pages.items()},PAGE,36,True)
    demand(conflicts(decoded())["distinct_alias_bytes"] == PAGE, "lost ancestor alias")
    put(PAGE,1,2*PAGE|1|nx)
    demand(conflicts(decoded())["conflict_bytes"] == 0, "ignored ancestor suppression")
    # Exhaust a small independently enumerated byte/page oracle, with duplicates
    # and partially overlapping extents represented by aligned pages.
    import itertools
    catalog = [row(i*PAGE,p*PAGE,rw=rw,nx=nxbit)
               for i,p,rw,nxbit in itertools.product(range(3),range(2),(False,True),(False,True))]
    count = 0
    for combo in itertools.combinations(catalog,3):
        if len({r[0] for r in combo}) != 3:
            continue
        expected = distinct_expected = 0
        for p in (0,PAGE):
            w = {r[0] for r in combo if r[1] == p and r[3]}
            x = {r[0] for r in combo if r[1] == p and not r[5]}
            if w and x:
                expected += PAGE
                if any(a != b for a in w for b in x):
                    distinct_expected += PAGE
        actual = conflicts(combo)
        demand((actual["conflict_bytes"],actual["distinct_alias_bytes"]) ==
               (expected,distinct_expected), "oracle disagreement")
        count += 1
    try:
        conflicts([row(0,1)])
    except ValueError as exc:
        demand(str(exc) == "invalid physical leaf", "wrong rejection")
    else:
        raise AssertionError("unaligned leaf accepted")
    print(f"Physical W^X reference: 8 targeted cases, {count} oracle combinations, 1 malformed rejection")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--archive",type=Path)
    parser.add_argument("--archive-sha256")
    parser.add_argument("--elf-sha256")
    args = parser.parse_args()
    if args.self_test and not args.archive:
        self_test()
    elif args.archive and args.archive_sha256 and args.elf_sha256 and not args.self_test:
        archived(args.archive,args.archive_sha256,args.elf_sha256)
    else:
        parser.error("use --self-test or --archive with both recorded digests")


if __name__ == "__main__":
    main()
