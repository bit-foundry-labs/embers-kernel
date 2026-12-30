# M06 application: evidence-to-model bridge (2026-12-27)

This is a review-only research artifact on draft #150, not a change to the
M06 gate or an authorization to build/switch page tables. The source of truth
is [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110), whose
December 26 update explicitly keeps Section D blocked.

## Exact evidence reviewed

- [Source at draft #150 base cdb2507f](https://github.com/bit-foundry-labs/embers-kernel/blob/cdb2507fc051ebd367aad70871508d08f5313574/rust-kernel/src/main.rs#L276-L285):
  check_boot_memory returns, KernelState is constructed locally, and run_kernel
  takes it by value. [KernelState](https://github.com/bit-foundry-labs/embers-kernel/blob/cdb2507fc051ebd367aad70871508d08f5313574/rust-kernel/src/kernel_state.rs)
  owns allocator and copied map values; Rust ownership does not relocate physical storage.
- [Contributor stack review](https://github.com/bit-foundry-labs/embers-kernel/issues/110#issuecomment-7944107118):
  one default max guest had 16 inherited stack pages inside a 107-page kind-5
  descriptor also containing live page tables. A throwaway migration/overwrite
  experiment reached READY and exercised some fault cases; this is not the
  checked-in implementation or permission to reclaim. Current reviewed source
  retains the old stack. The 13,096-byte default and 16,216-byte feature
  lower bounds are not stack extrema or worst-case sizing evidence.
- [Draft #149](https://github.com/bit-foundry-labs/embers-kernel/pull/149)
  at 6a609415c47c6e62cf40ef5febd11963652b3328 is independent and unmerged.
  [Exact boot CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502256)
  on max and qemu64 reported post-init RSP depth 7,328 bytes, state base
  3,672 bytes below top, state size 3,616 bytes. The object's end is 56
  bytes below top; its extent is contained between the sampled RSP and
  dummy slot (8 bytes below top). Do not add size to RSP depth. Taking
  an address can perturb layout, and the helper may have its own frame.
  All four workflows on that exact draft head passed; no independent
  review was visible in the PR timeline at this review.
- The inherited window is 16 pages (64 KiB), **not** the proposed transition
  stack of 16 KiB (four pages; [source](https://github.com/bit-foundry-labs/embers-kernel/blob/cdb2507fc051ebd367aad70871508d08f5313574/rust-kernel/src/transition_stack.rs)).
  A 16,216-byte lower bound leaves at most 168 bytes if that observed path
  were run from entry on the smaller stack. It cannot establish safe capacity.
- [UEFI observation](https://github.com/bit-foundry-labs/embers-kernel/issues/110#issuecomment-7964777253)
  and [#145 CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52064129228):
  early RSP-8 uses 4 KiB leaves in the eight BIOS boots and 2 MiB leaves
  in eight OVMF boots. ELF/BSS checks still use 4 KiB leaves only. The pool
  was approximately 7 MiB in the contributor's OVMF setup; do not assume
  a BIOS budget or generalize to all firmware/hardware.
- [Capture review](https://github.com/bit-foundry-labs/embers-kernel/issues/110#issuecomment-7960565978):
  same-layout substituted serial can match CR3; #147 improves negative controls
  but does not give serial an authenticated boot identity. A matching label
  is not evidence of same-launch capture.
- All five workflows at v5 c9bea89bc5ae5238af12eaf277e6570e51305a33
  completed successfully, including [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52149840334),
  [exceptions](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52149840307),
  [memory](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52149840302),
  [host DARH](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52149840297)
  and hygiene. They do not include draft #149's unmerged probe.
  No independent #150 review was visible in its timeline.

## Model-to-gate mapping

| Requirement from #110 | Current evidence vs DARH assumption | Next evidence and environment |
| --- | --- | --- |
| Single enforced allocator authority / ownership | Kind-5 classification and copied metadata are not capability; v1/v5 assume candidate and inventory, not enforced owner. | Source audit of alternate paths plus production-source host tests; read-only QEMU capture of actual pool/owner extents, then hardware-specific map/firmware validation. |
| Full extent / real 4 KiB backing | v1 models 4 KiB/2 MiB leaves; v5 uses synthetic frame numbers. #149 samples one placement, not the entire stack or peak. | Host interval/alias controls now; exact-image QEMU mapping across complete live ranges and capacity study with instrumentation perturbation accounted for. No backing initialization or writes in this batch. |
| State and stack lifetime | v5 move and leave actions are assumptions. Source hands state by value; binary last read may change with compilation or future uses. | Source/design audit of post-init handoff ABI and explicit stable storage, proof of no return/back-reference, guard/headroom and interrupt/fault frame budget. Environment-dependent later checks on exact image; no stack switch authorized. |
| Full survival inventory | Root exclusion alone misses descendant tables, alias and unknown owners. Current inherited translations are not candidate-root survival. | Host manifest and table overlap controls below, full read-only table/inventory capture and independent expected backing; compare modeled candidate translations offline before any proposed write. |
| Table construction constraints | DARH is not a page-table constructor; checks do not establish CPU semantics. | Host reserved-bit, permission (including W^X/NX), width and mode negative controls; environment-dependent CPUID, CR0/CR4/EFER, PCID/global/TLB semantics; hardware-specific confirmation later. |
| Retirement and quiescence | v3/v4/v5 assume atomic transitions, complete borrower set and nonwrapping revision/generation in bounds. | Host production synchronization design and weak-memory/interrupt reasoning, per-CPU cessation/ack and stale epoch controls; QEMU single-BSP evidence not sufficient for SMP/device/DMA. Generic reclamation stays unsupported. |
| Descriptor / IST / failure route | Review #80 found gaps addressed by #138–141; QEMU cache/accessed-bit behavior not identical to hardware. | Preserve existing gates; full UEFI fault matrix and hardware descriptor/IST checks later. No broadened claim. |

## New targeted host-only experiment

`m06_inventory_reference.py` supplies an independent **synthetic** expected
manifest of role identifiers/virtual extents and expected physical table
frames. Each observation row carries a scope (boot, image, revision, root);
the model rejects unmatched, missing, duplicate or extra rows, stale labels,
truncated spans, incomplete mappings, candidate mismatch, open or incomplete
inventory, and overlaps with any listed live table (including a descendant
even if CR3 itself is disjoint). It calls the existing interval predicate for
virtual-to-physical dependency overlap rather than replacing it.

The positive fixture has 11 illustrative roles and a four-frame table list;
its 3,616-byte state straddles two synthetic pages to exercise a final-page
alias. These are not actual captured coordinates, a complete production role
list, an authenticated identity, or a discovered/validated page-table graph.
The independently populated plan is trusted input and must eventually be
established separately; matching forged scope labels or equally incomplete
plans/observations are not detected. The model does not establish actual
survival under a new root, stack-capacity bound, revision atomicity,
concurrency, CPU ordering or physical ownership. It does not alter v5.

21 targeted negative cases, two positive controls and all 256 combinations
of eight independent evidence faults are checked. Only the all-clear
combination is eligible, conditional on truthful manifest inputs. No release
method exists. v1 accepting an asserted empty inventory is a documented
assumption, not a production defect: the separate manifest rejects omission
relative to the expected set. Run from repository root:
`python3 research/darh/m06_inventory_reference.py`.

**Decision:** keep Section D blocked. Next stage: convert these mappings into
a concrete sequence of non-device implementation/test design and QEMU vs
hardware evidence requirements; no privileged modifications.
