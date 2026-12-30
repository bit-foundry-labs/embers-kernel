#!/usr/bin/env python3
"""Independent offline ownership oracle for the captured default M06 boot path."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import zipfile

import m06_retained_bounds as bounds

PAGE = 4096
LIMIT = 1 << 64
MINIMUM = 0x100000
MIN_PAGES = 16
HEAD = "c1c52eaf09df04ba3ec1d43dfa047310bb6f5d0a"
ARCHIVES = {
    "max-bios": "e5e699d24b0593c43eb7f355bab5cdcf71097c3b3c43756fe2d58e99dd04b88f",
    "qemu64-bios": "235298f6bcf6c7783922a08ac725b153fc4aed3fa6cfa56dceb35b0ef717b503",
    "max-ovmf": "104d23065f77b8fbf4c554d8a6321fc404f5043ef189a0a41b5af11e86b7fb89",
    "qemu64-ovmf": "142e6138823c5bba545902826a0ea807eff9783f0909f7aee77c267ebbf3246e",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def interval(base, size):
    require(type(base) is int and type(size) is int
            and 0 <= base < LIMIT and 0 < size < LIMIT - base, "invalid extent")
    return base, base + size


def intersects(a, b):
    return a[0] < b[1] and b[0] < a[1]


def expected_pool(regions):
    """Select lowest eligible aligned span from independently decoded map."""
    require(0 < len(regions) <= 128, "invalid map count")
    rows = [(interval(b, n), kind) for b, n, kind in regions]
    for i, (span, kind) in enumerate(rows):
        for other, other_kind in rows[:i]:
            require(not intersects(span, other) or not ({kind, other_kind} & {0, 5}),
                    "ambiguous usable/reclaimable map")
    options = []
    for (start, end), kind in rows:
        if kind == 0:
            first = max(start, MINIMUM)
            # Python integers do not overflow, but Rust's checked u64
            # alignment must reject the entire map even if another span fits.
            require(first <= LIMIT - PAGE, "alignment overflow")
            a = ((first + PAGE - 1) // PAGE) * PAGE
            b = end // PAGE * PAGE
            if b - a >= MIN_PAGES * PAGE:
                options.append((a, b))
    require(options, "no numeric pool")
    return min(options)


def compare(regions, observed_pool, claims, remaining, protected):
    """Return consistency of numeric accounting only, never ownership authority."""
    start, end = expected_pool(regions)
    pages = (end - start) // PAGE
    require(observed_pool == (start, end, pages), "reported pool differs from raw map")
    require(claims == (start, start + PAGE), "wrong, duplicate or out-of-order claim")
    require(type(remaining) is int and remaining == pages - 2, "claim conservation")
    require(protected, "empty protected inventory")
    for name, base, size in protected:
        require(not intersects((start, end), interval(base, size)),
                f"numeric pool intersects observed {name}")
    return pages


def raw_map(z, prefix, report, serial):
    """Recover map from captured response/pointer bytes, not JSON map rows."""
    offset = int(bounds.single(r"^ADDRESS: HHDM offset = (0x[0-9a-f]+)$", serial), 16)
    raw = {}
    for line in z.read(prefix + "metadata-reads.jsonl").splitlines():
        row = json.loads(line)
        data = bytes.fromhex(row["hex"])
        key = (row["pa"], row["size"])
        require(len(data) == row["size"] and key not in raw, "bad/duplicate raw read")
        raw[key] = data

    def read(va, size):
        require(va >= offset and (va - offset, size) in raw, "missing raw pointer target")
        return raw[va - offset, size]

    request = report["roles"]["embers_rust_kernel::boot_memory::MEMORY_MAP_REQUEST"]
    require(len(request) == 1 and request[0]["size"] == 48, "unsupported request geometry")
    req_key = (request[0]["pa"], 48)
    require(req_key in raw, "missing raw request")
    req = raw[req_key]
    req_words = struct.unpack("<6Q", req)
    require(req_words[:5] == (0xc7b1dd30df4c8b88, 0x0a82e883a194f07b,
                              0x67cf3d9d378a806f, 0xe304acdfc50c3c62, 0),
            "bad memory-map request header")
    response_va = req_words[5]
    rev, count, pointer_va = struct.unpack("<QQQ", read(response_va, 24))
    require(rev == 0 and 0 < count <= 128, "bad raw header")
    pointers = struct.unpack(f"<{count}Q", read(pointer_va, count * 8))
    require(len(set(pointers)) == count, "duplicate raw pointer")
    entries = [struct.unpack("<QQQ", read(p, 24)) for p in pointers]
    require(entries == [(x["base"], x["length"], x["kind"]) for x in report["boot_map"]],
            "raw map does not match report")
    return entries


def expect_reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("negative control accepted")


def controls(regions, pool, claims, remaining, protected):
    compare(regions, pool, claims, remaining, protected)
    start, end, pages = pool
    cases = [
        (regions, (start + PAGE, end, pages - 1), claims, remaining, protected),
        (regions, pool, claims[::-1], remaining, protected),
        (regions, pool, (claims[0], claims[0]), remaining, protected),
        (regions, pool, (claims[0], claims[1] + PAGE), remaining, protected),
        (regions, pool, claims, remaining + 1, protected),
        (regions, pool, claims, remaining - 1, protected),
        (regions, pool, claims, remaining, protected + [("partial owner", end - 1, 2)]),
        (regions, pool, claims, remaining, protected + [("table", start, PAGE)]),
        (regions, pool, claims, remaining, protected + [("unclaimed owner", end - PAGE, PAGE)]),
        (regions + [(start, 1, 1)], pool, claims, remaining, protected),
        (regions + [(start, PAGE, 5)], pool, claims, remaining, protected),
        (regions, pool, claims, remaining, []),
    ]
    for case in cases:
        expect_reject(lambda: compare(*case))
    # Adjacent ownership is safe for this numerical test; the inventory is still partial.
    compare(regions, pool, claims, remaining, protected + [("adjacent", end, 1)])
    return len(cases)


def boundary_controls():
    """Pin selector arithmetic and scope at the u64 and page boundaries."""
    start = MINIMUM
    valid = (start, MIN_PAGES * PAGE, 0)
    expected = (start, start + MIN_PAGES * PAGE)
    # The last aligned address can be rounded safely; one byte later cannot.
    near_limit = (LIMIT - PAGE + 1, 1, 0)
    invalid = [
        [valid, near_limit],
        [near_limit, valid],
        [valid, (LIMIT - 1, 1, 1)],  # exclusive end cannot be 2**64
        [valid, (LIMIT - PAGE, 0, 1)],
        [(start, (MIN_PAGES - 1) * PAGE, 0)],
        [(start + 1, MIN_PAGES * PAGE, 0)],  # inward alignment loses a page
        [(start - PAGE, MIN_PAGES * PAGE, 0)],  # low-memory cutoff loses a page
    ]
    for regions in invalid:
        expect_reject(lambda: expected_pool(regions))

    positives = [
        ([valid], expected),
        ([valid, (LIMIT - PAGE, 1, 0)], expected),
        ([valid, (LIMIT - PAGE + 1, 1, 1)], expected),  # non-usable: no rounding
        ([(start + 1, (MIN_PAGES + 1) * PAGE, 0)],
         (start + PAGE, start + (MIN_PAGES + 1) * PAGE)),
        ([(start - PAGE, (MIN_PAGES + 1) * PAGE + 1, 0)], expected),
    ]
    for regions, pool in positives:
        require(expected_pool(regions) == pool, "wrong aligned pool boundary")

    # A one-byte intersection from below must not be mistaken for adjacency.
    claims = (start, start + PAGE)
    observed = (*expected, MIN_PAGES)
    compare([valid], observed, claims, MIN_PAGES - 2,
            [("adjacent owner", start - 1, 1)])
    expect_reject(lambda: compare([valid], observed, claims, MIN_PAGES - 2,
                                  [("partial owner", start - 1, 2)]))
    # Reclaimable/non-usable overlap must fail, non-{0,5} overlap may pass,
    # and >128 regions or boolean bounds must be rejected.
    reclaim = (start + (MIN_PAGES + 1) * PAGE, PAGE, 5)
    nonusable_a = (start + (MIN_PAGES + 2) * PAGE, PAGE, 1)
    nonusable_b = (nonusable_a[0], PAGE, 2)
    expect_reject(lambda: expected_pool([valid, reclaim, (reclaim[0], PAGE, 1)]))
    expect_reject(lambda: expected_pool([valid] + [(0x10000 + i * PAGE, 1, 1) for i in range(128)]))
    expect_reject(lambda: interval(True, PAGE))
    require(expected_pool([valid, nonusable_a, nonusable_b]) == expected,
            "non-usable overlap altered selection")
    print("boundary: 11 negative controls; 7 positive controls")


def raw_map_controls():
    """Verify raw_map request/response parsing without external archives."""
    offset = 0xffff800000000000
    req_pa, resp_pa, ptrs_pa, ent0_pa, ent1_pa = (0x2000, 0x3000, 0x4000, 0x5000, 0x5020)
    req_id = (0xc7b1dd30df4c8b88, 0x0a82e883a194f07b, 0x67cf3d9d378a806f, 0xe304acdfc50c3c62, 0)
    boot_map = [dict(base=MINIMUM, length=32 * PAGE, kind=0),
                dict(base=MINIMUM + 32 * PAGE, length=PAGE, kind=5)]

    def make_zip(bad_req=None, resp_rev=0, ptrs=None, count=2, extra_ents=()):
        records = [
            dict(pa=req_pa, size=48, hex=struct.pack("<6Q", *(bad_req or req_id), offset + resp_pa).hex()),
            dict(pa=resp_pa, size=24, hex=struct.pack("<QQQ", resp_rev, count, offset + ptrs_pa).hex()),
            dict(pa=ptrs_pa, size=count * 8, hex=struct.pack(f"<{count}Q", *(ptrs or [offset + ent0_pa, offset + ent1_pa])).hex()),
            dict(pa=ent0_pa, size=24, hex=struct.pack("<QQQ", boot_map[0]["base"], boot_map[0]["length"], boot_map[0]["kind"]).hex()),
            dict(pa=ent1_pa, size=24, hex=struct.pack("<QQQ", boot_map[1]["base"], boot_map[1]["length"], boot_map[1]["kind"]).hex()),
            *extra_ents,
        ]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("p/metadata-reads.jsonl", "\n".join(json.dumps(r) for r in records) + "\n")
        buf.seek(0)
        return zipfile.ZipFile(buf)

    report = dict(
        roles={"embers_rust_kernel::boot_memory::MEMORY_MAP_REQUEST": [dict(pa=req_pa, size=48)]},
        boot_map=boot_map,
    )
    serial = f"ADDRESS: HHDM offset = 0x{offset:016x}\n"
    with make_zip() as z:
        assert raw_map(z, "p/", report, serial) == [(r["base"], r["length"], r["kind"]) for r in boot_map]
        altered = dict(report, boot_map=[dict(boot_map[0], kind=1), boot_map[1]])
        expect_reject(lambda: raw_map(z, "p/", altered, serial))
    dup_report = dict(report, boot_map=[boot_map[0], boot_map[0]])
    many_ents = [dict(pa=0x6000 + 24 * i, size=24, hex=struct.pack("<QQQ", MINIMUM, PAGE, 1).hex())
                 for i in range(129)]
    many_report = dict(report, boot_map=[dict(base=MINIMUM, length=PAGE, kind=1)] * 129)
    for bad, rep in (
        (make_zip(bad_req=(req_id[0] ^ 1, *req_id[1:])), report),
        (make_zip(resp_rev=1), report),
        (make_zip(ptrs=[offset + ent0_pa, offset + ent0_pa]), dup_report),
        (make_zip(ptrs=[offset + e["pa"] for e in many_ents], count=129, extra_ents=many_ents), many_report),
    ):
        with bad as z:
            expect_reject(lambda: raw_map(z, "p/", rep, serial))
    print("raw_map: 1 positive control; 5 negative controls (synthetic archive)")


def self_test():
    start = MINIMUM
    regions = [(start, 32 * PAGE, 0), (start + 32 * PAGE, PAGE, 5)]
    pool = (start, start + 32 * PAGE, 32)
    claims = (start, start + PAGE)
    protected = [("inherited table", pool[1], PAGE)]
    assert controls(regions, pool, claims, 30, protected) == 12
    # A large later region cannot displace the lowest sufficient interval.
    assert expected_pool(regions + [(start + 64 * PAGE, 64 * PAGE, 0)]) == pool[:2]
    assert expected_pool(list(reversed(regions))) == pool[:2]
    raw_map_controls()
    print("synthetic: 12 negative controls; adjacent/reordered/later-region positives")


def replay(directory):
    total = rejected = raw_rejected = 0
    for lane, digest in sorted(ARCHIVES.items()):
        archive = directory / f"m06-inherited-{lane}.zip"
        require(hashlib.sha256(archive.read_bytes()).hexdigest() == digest, "archive mismatch")
        with zipfile.ZipFile(archive) as z:
            require(len(z.namelist()) == len(set(z.namelist())), "duplicate member")
            require("commit=" + HEAD in z.read("m06-capture-build.txt").decode(), "wrong head")
            elf = z.read(bounds.PREFIX + "kernel.elf")
            require(bounds.sha(elf) == bounds.ELF, "wrong ELF")
            symbols = bounds.exact_instructions(elf)
            for launch in ("launch-a", "launch-b"):
                result, report, rawserial = bounds.check_launch(z, launch, symbols)
                prefix = bounds.PREFIX + launch + "/"
                serial = rawserial.decode("ascii").replace("\r\n", "\n")
                regions = raw_map(z, prefix, report, serial)
                altered_map = [dict(x) for x in report["boot_map"]]
                altered_map[0]["kind"] ^= 1
                expect_reject(lambda: raw_map(
                    z, prefix, dict(report, boot_map=altered_map), serial))
                raw_rejected += 1
                pool = tuple(report["initial_pool"][x] for x in ("base", "end", "pages"))
                claims = tuple(int(bounds.single(
                    rf"^MEMORY: frame claim {i} = (0x[0-9a-f]+)$", serial), 16)
                    for i in (1, 2))
                remaining = result["reported_remaining_pages"]
                stack = [int(x, 16) for x in result["minimum_physical"]]
                protected = [("conditional stack minimum", stack[0], stack[1] - stack[0])]
                protected += [("table", int(Path(n).stem, 16), PAGE)
                              for n in z.namelist()
                              if n.startswith(prefix + "tables/") and n.endswith(".bin")]
                protected += [(name, row["pa"], row["size"])
                              for name, rows in report["roles"].items() for row in rows]
                pages = compare(regions, pool, claims, remaining, protected)
                rejected += controls(regions, pool, claims, remaining, protected)
                total += 1
                print(f"{lane}/{launch}: {pages} numeric pages, 2 claimed, "
                      f"{remaining} numeric unclaimed; {len(protected)} protected intervals")
    print(f"offline: {total} captures consistent; {rejected} accounting and "
          f"{raw_rejected} report-map mutations rejected")
    print("Partial observed inventory only; unclaimed does not mean physically free.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archives", type=Path)
    args = parser.parse_args()
    self_test()
    boundary_controls()
    if args.archives:
        replay(args.archives)
