# M06 ghost ownership: independent numeric accounting

Review-only follow-up to #150 and #110, based on
`c1c52eaf09df04ba3ec1d43dfa047310bb6f5d0a`. No kernel code changes.

## Research question

Can independent expected accounting detect a plausible but inconsistent
pool, claim sequence, or protected physical interval even if a guest reports
success? Inspired by Memarian et al., *Ghost in the Android Shell: Pragmatic
Test-oracle Specification of a Production Hypervisor*, SOSP 2025
([DOI](https://doi.org/10.1145/3731569.3764817)). This is a small offline
adaptation, not the paper's runtime ghost-state system.

The independent Python oracle is intentionally not the Rust allocator and
is not runtime authority (see CONTRIBUTING.md). It reconstructs the captured
Limine map from recorded request/response/pointer-array/entry bytes; the
request address is obtained from the captured role manifest, whose mapping
is checked by the existing retained-bounds audit. It compares the decoded
map to the collector's reported map, selects the lowest sufficient aligned
kind-0 span, and checks the two ordered reported claims and remaining page
count against the original interval. It additionally rejects any overlap
with captured table frames, listed role intervals, or the conditional 64 KiB
inherited stack minimum. The Rust policy examined is
[rust-kernel/src/memory.rs](https://github.com/bit-foundry-labs/embers-kernel/blob/c1c52eaf09df04ba3ec1d43dfa047310bb6f5d0a/rust-kernel/src/memory.rs)
and the default claim reporting in
[rust-kernel/src/main.rs](https://github.com/bit-foundry-labs/embers-kernel/blob/c1c52eaf09df04ba3ec1d43dfa047310bb6f5d0a/rust-kernel/src/main.rs).

## Executed offline

    python3 research/darh/m06_ghost_ownership.py
    python3 research/darh/m06_ghost_ownership.py --archives /path/to/four/ZIPs

The second command requires the four pinned exact-head capture archives from
[Actions run 52290758485](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52290758485),
saved under the names shown in the script. It also uses objdump and nm via
the prior retained-bounds checker. No download, QEMU launch or guest access
is part of this command. Archive identity, exact ELF and same-launch
observations are rechecked against prior recorded evidence; the archive
digest is a pin, not a general hardware attestation.

Local Python runs on 2026-12-28:
- 12 synthetic negative accounting controls rejected; adjacency, reordered
  map and later larger region positive checks passed.
- All eight retained default QEMU captures consistent (two per BIOS/OVMF,
  max/qemu64); 96 capture-specific accounting mutations and eight altered
  report-map mutations rejected. The existing retained-bounds controls
  also ran, but are not counted as new ghost tests.
- Initial numeric pool: 65,081 BIOS pages in three launches, 65,097 in the
  other; OVMF 1,792 in all four. Each reported two claims. Numeric remainder
  is respectively 65,079, 65,095 or 1,790. These are per-capture counts,
  not unique frames, not usable hardware capacity, and not measurements
  made by this experiment.
- Python compilation passed. Rust/QEMU not installed locally. No new boot
  or physical testing; the research CI addition runs only the synthetic
  self-test, not artifact replay.

## Selector boundary review (2026-12-28)

On the original #151 head `8509052cf8fc402fb16c40befb84787c8b8bd154`,
the Python oracle accepted the low pool when a second usable entry
started at `2**64 - 4095` with length 1. The entry extent is representable,
but Rust's `page_align_up` uses checked addition of 4095, so
`select_pool` rejects the entire map with `AddressOverflow`, independent
of which region comes first. This is a source-derived Rust verdict;
Rust was not available for local execution. The Python counterexample
was executed against the original verified Git blob.

The oracle now explicitly checks the alignment addition before rounding
usable entries. Eight new negative and six positive boundary controls
pin the exact u64 edge, zero and overflowing extents, inward alignment,
the minimum 16-page threshold, the 1 MiB cutoff, and one-byte protected
interval overlap versus adjacency. The existing CI command runs these
controls as well as the original 12 negatives.

Local mutation review: the new boundary controls rejected all 11 isolated
Python variants: omitted alignment guard; strict inequality at its safe
edge; treating kind 1 as selectable; inclusive overflowing end; zero
extent acceptance; rounding start down; rounding end up; accepting 15
pages; rejecting 16 pages; omitting the low-memory cutoff; and ignoring
protected interval overlap. These were temporary source substitutions,
not committed production changes or a general mutation score.

Replayed the four SHA-256-pinned archives again: all eight captures
consistent, 96 accounting and eight report-map mutations rejected.
Python compilation and whitespace checks passed. This is offline replay
of the same historical captures, not new QEMU, Rust execution or hardware
evidence. The new malformed maps are synthetic arithmetic fixtures, not
claims about possible physical addresses on the current x86-64 CPU.

## Boundaries and next gate

A protected interval is evidence of an observed dependency, not a complete
ownership record. Overlapping roles in the same page may be legitimate;
the oracle checks overlap with the *entire original numeric pool*, not
conflicts among roles. HHDM mapping alone is not ownership. Unknown owners,
unobserved allocations, firmware/device effects and lifecycle transitions
remain unresolved. The raw map relies on the captured bootloader data and
prior capture/decoder assumptions. The ghost check does not observe the
allocator's internal ledger or prove actual claim issuance; it checks
reported claims against independently derived numeric expectations.
Mutation success is not a proof of all possible faults.

The next increment is a separately reviewed observation of actual owner
ledger state and all alternate allocation paths, with independently expected
role/owner completeness. Do not reinterpret numeric unclaimed pages as
physically free. No page-table write, frame zeroing, CR3 change, stack
switch, reclamation or closure of Section D. No merge authorized.
