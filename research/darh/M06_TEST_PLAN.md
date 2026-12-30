# M06 implementation and validation sequence (2026-12-27)

Review-only plan on draft #150. This does not authorize any implementation
that changes boot behavior. [#110 Section D](https://github.com/bit-foundry-labs/embers-kernel/issues/110)
is the controlling stop; [#149](https://github.com/bit-foundry-labs/embers-kernel/pull/149)
is separate and unmerged. Follow the order below rather than expanding DARH
as an unrelated framework.

## A. Establish the exact target and evidence baseline (host; now)

1. Pin source commit, Rust toolchain, target, release configuration, feature
   set, Limine revision, ISO and ELF SHA-256. Do not combine #149 with #150
   or assume results from one head attach to another.
2. Reproduce existing host checks: from the exact checkout, run
   `make rust-transition-stack-test`, `make rust-paging-research-test`,
   `make rust-pte-fields-test`, `make rust-paging-mode-test` and
   `make rust-active-pte-test`. Keep actual-source tests distinct from model
   Kani/TLC/GenMC harnesses. Verify relevant production allocator authority
   paths (not just standalone mock gates).
3. Run the five Python suites below with `--self-test`. Keep assertions on;
   do not use Python -O. No guest is launched. Repeat all DARH host CI,
   including the existing 48,600 exact replay and v3–v5 TLC, separately.
4. Audit `kernel_entry` -> `check_boot_memory` -> local `KernelState` ->
   `run_kernel` (source at the prior research head). Record allocation,
   construction, move/drop, call ABI, compiler-generated copies/spills, and
   possible return/unwind/back-reference paths. A by-value Rust move is not
   a physical relocation proof. Review [contributor evidence](https://github.com/bit-foundry-labs/embers-kernel/issues/110#issuecomment-7944107118).

Exit A: exact source and fixtures reproducible; open assumptions explicitly
listed. No gate status changes.

## B. Size and design the handoff (host analysis first; exact image later)

Proposed next implementation after separate authorization: keep the
inherited stack for the entire expensive boot-memory initialization;
establish a clearly owned stable destination for KernelState and a
post-initialization no-return handoff design. This is a design candidate,
not a chosen ABI or implemented stack switch.

- Analyze release ELF and disassembly for the exact feature/default builds:
  frame adjustment, hidden copies, indirect calls, compiler spills and
  alignment, red-zone policy and assembly entry/exit clobbers. Resolve
  unbounded recursion or dynamic-frame paths; unknown costs block approval.
- Budget the maximum supported post-handoff call chain plus synchronous
  exception frames (UD/GP/PF use current stack), asynchronous/NMI paths if
  enabled, guard policy, alignment, instrumentation overhead and an explicit
  reviewed margin. DF uses a separate IST1 path; prove it separately.
- A 16 KiB transition BSS probe is not capacity evidence. 16,216 bytes was
  a lower bound for a different full path; #149's post-init sample (7,328)
  includes its local state and is not a peak. Do not add 3,616 to it or
  subtract the sampled depth from 16 KiB as a guaranteed margin.
- Use exact-build static analysis plus later QEMU high-water observation
  (with perturbation documented) and conservative bound; a watermark alone
  cannot prove all paths. If no justified margin exists, revise the size
  or placement proposal, not the evidence gate.

Exit B: reviewed design/call graph and conservative supported-stack budget,
with unknowns either resolved or blocked. No live stack switch now.

## C. Same-launch capture and full mapping inventory (QEMU/environment)

Before using a capture for any future review, bind serialized observations
to one launch, immutable ELF/ISO hashes, QEMU/firmware/CPU versions, RAM,
features, capture ID, root and pause point. The launch controller should
retain immutable per-launch raw serial/QMP evidence, verify correspondence,
and reject wrong/missing/duplicate rows. A matching CR3 or label is not
authentication; test the [same-layout substitution gap](https://github.com/bit-foundry-labs/embers-kernel/issues/110#issuecomment-7960565978).
Require independently sourced role extents and expected backing from
linker/source/allocator and walk all relevant pages, not only first/last.

Plan to use the existing [rust-boot workflow](https://github.com/bit-foundry-labs/embers-kernel/blob/79b8df18d976ae8892874a71e1409bb0644ddbd1/.github/workflows/rust-boot.yml)
for its actual build/launch commands, with qemu64 and max, BIOS and OVMF,
default and transition-stack-smoke separately. Keep distinct immutable
ELFs and logs per configuration (the make target overwrites default paths).
Example existing workflow commands, **for later QEMU reproduction**, not
run here:

    make rust-iso
    python3 scripts/check_active_pte_qmp.py --cpu max --iso build/embers-rust.iso --elf rust-kernel/target/x86_64-unknown-none/release/embers-rust-kernel

The feature variant uses `make rust-iso RUST_FEATURES="--features transition-stack-smoke"`
and adds `--feature-stack`; OVMF runs add `--ovmf /usr/share/ovmf/OVMF.fd`
only when the exact firmware is installed and identified. The existing
feature guest probes private static BSS using restored bytes; the host QMP
walker is read-only. Do not extend guest writes, modify PTEs, change CR3,
switch stacks or overwrite inherited storage in this work. The default build
must omit BOOTSTACK markers as in #149.

Capture actual extent/backing for code, rodata, data/BSS, stack window,
KernelState/allocator/map, GDT/IDT/TSS/IST1/fault path and all live bootloader
objects; enumerate reachable inherited table frames with level-aware
validation, dedup and cycle/unsupported-mode refusal, under a stable pause
and known capture scope. Account for physical aliases, 2 MiB leaf backing,
partial pages, shared descriptors and remaining owners. A read-only walker
cannot establish global ownership by itself. Require actual pool budget per
launch; OVMF's reported ~7 MiB is not a general guarantee.

Exit C: no missing or ambiguous inventory, no mismatched scope or unknown
translation; explicit separate coverage of UEFI exception matrix (not yet
complete), full stack extent and state placement. All observed mappings are
still inherited, not candidate-root survival.

## D. Candidate comparison and retirement design (offline; no physical effect)

Build candidate translations only as a host data structure; derive expected
backing independently, compare old/model candidate per byte interval and
effective permissions, reject same wrong frame under both roots, malformed
MAXPHYADDR/reserved bits, wrong W^X/NX policy, alias, incomplete inventory,
or unsupported page sizes. Do not install any root or allocate/zero live
candidate frames. Reuse existing page-research tests, not a parallel
production implementation.

Design single authority for real allocations (including quarantine and
alternate paths), explicit nonrepeating capture/lifetime/CPU epochs, and
drained reference protocol. DARH review token is not authority. With
inherited RSP or KernelState still live, or any root/descendant/alias overlap,
deny retirement. Unknown CPU/TLB/interrupt/DMA or device participants deny
reclamation. Validate stale/mixed identities, missed acknowledgments, and
actual weak-memory/interrupt assumptions separately from atomic model.
Generic reclamation remains unsupported on current single-BSP setup.

Exit D: reviewed offline design and hostile-input tests; candidate-root,
real backing and quiescence remain unproven. Section D remains blocked even
if A–D host work passes.

## E. Physical hardware evidence (later, separately approved)

On a suitable x86-64 test machine, not a production installation, record
CPU/stepping/microcode, CPUID widths/features, CR0/CR4/EFER, firmware/UEFI
configuration, Secure Boot state, bootloader/build identity and RAM map.
Confirm actual stack/firmware backing and effective permissions, architecture
descriptor/IST behavior and fault routes, including hardware accessed/busy
semantics that may differ from TCG. Verify the platform-specific owner and
reserved ranges, interrupt/CPU topology, and actual TLB/PCID/global and
quiescence requirements. Firmware/serial collection procedure must be
reviewed and platform-specific. Do not run a physical transition, page-table
write, or reclaim experiment until separate explicit approval and all
required pre-write evidence. No equipment or user action needed today.

## Executed non-device checks

At 79b8df18d976ae8892874a71e1409bb0644ddbd1 (#150, before this batch), all five
workflows passed: [host](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52170612917),
[hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52170612988),
[boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52170612943),
[exceptions](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52170612940),
[memory](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52170612937).
At 6a609415c47c6e62cf40ef5febd11963652b3328 (#149), all four workflows
passed, including [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502256).
Neither draft has independent review visible in its timeline.

Fetched five Python blobs at each exact head into two separate scratch
directories and verified each Git blob SHA-1 over the actual bytes.
Ran `python3 SCRIPT --self-test` for each of:

- scripts/check_active_pte_qmp.py
- scripts/check_descriptor_qmp.py
- scripts/check_reserved_frame_hhdm_qmp.py
- scripts/check_paging_snapshot.py
- scripts/check_elf_loads.py

Ten suite executions passed (five per head, not ten independent source
implementations; four files are byte-identical). Rust and QEMU executables
were absent locally. No live or physical test was run in this batch.
The #150 host workflow additionally replays these five actual checker
self-tests, independently of QEMU setup; no safety gate is replaced.

The new `m06_probe_boundary.py` requires verified exact #149 source
blobs and exercises its actual `inspect_entry_window` with synthetic
4 KiB and 2 MiB table words against an independent half-open geometry oracle:
1,004 cases, 62 fit, 942 rejected, six separate positive evidence-boundary
witnesses. Both correctly reported and intentionally underreported sizes
or alternative in-range bases fit. This does not assert a checker defect:
its documented job is geometry, not object identity or stack capacity.
No real addresses or QMP reads are used. No claim of live UEFI #149
coverage. Run against a directory containing the five sources retrieved
at that exact #149 head, not the #150 checkout:

    python3 research/darh/m06_probe_boundary.py /path/to/exact-149/scripts

The harness verifies three required blobs itself and refuses mismatches
before evaluating code; no network download is built into the harness.
It executes verified source bytes directly, avoiding stale bytecode.
This separate replay is not in the #150 workflow because #149 is not merged.
No production source, PR #149 or Section D was changed.

A/B follow-up: [release stack audit](M06_RELEASE_STACK_AUDIT.md) and
[exact-release RSP CFG audit](M06_RELEASE_CFG.md) pin the prior CI-built
ELFs, provide conditional RSP/call-depth estimates and single fatal-stub
costs, and independently derive static virtual LOAD/descriptor ranges.
The full-entry 16 KiB proposal fails the conservative margin; a current
post-init scalar call path is not a bound for a future handoff. B's new
implementation/alias/physical capacity requirements remain blocked.
Next: C, obtain complete inherited mapping evidence with independently
sourced role extents and same-launch serial/QMP provenance, or explicitly
record unavailable portions. Then offline D and hands-on E checklist.

C follow-up: [inherited capture protocol](M06_INHERITED_CAPTURE.md)
adds independent read-only review acquisition for the default image plus
host fixtures. It deliberately does not replace the existing boot gate.
See exact-head CI and artifacts in #150 before counting any live run.
Full stack/state lifetime, unenumerated owners, candidate comparison and
physical evidence remain blocked.

Morning consolidation: [exact-head ledger, retained minimum-window audit and
hardware checklist](M06_MORNING_LEDGER.md). All four default capture lanes
completed; eight ZIP-pinned replays reconstructed a conditional minimum
64 KiB window from exact default ELF ABI plus halted registers, checked all
128 page observations and 408 listed role intervals, and rejected 80
host-only mutations. This advances C beyond isolated RSP samples, not the
actual allocation bounds or proof of a materialized/live KernelState.
The earliest next increment is the independently sourced actual allocation
and full state/owner lifetime, then offline candidate comparison. Section D
and physical experiments remain blocked.
