# M06 overnight evidence ledger and hands-on readiness (2026-12-28)

**Decision: BLOCKED.** Review-only draft #150; no production boot change,
candidate table write, stack switch, CR3 change, reclamation or hardware
test. [#110 Section D](https://github.com/bit-foundry-labs/embers-kernel/issues/110)
still controls. [#149](https://github.com/bit-foundry-labs/embers-kernel/pull/149)
remains distinct and unmerged; no independent submitted review or inline
review thread on either draft at morning recheck.

## Exact-head ledger

Re-read GitHub refs, issue/review history, contribution instructions and
Actions statuses before the morning work. Prior commits below are evidence
identities, not interchangeable approvals. All five listed workflows at
each #150 head and all four at #149 completed successfully on fresh recheck.
The release/collector jobs are review-only additions, not replaced gates.

| Exact source commit | Evidence / completed CI |
| --- | --- |
| `dea89d84173627a37dc651f8e424b06ee91217a4` | [host 52191924671](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924671), [hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924555), [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924643), [M03](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924565), [M04](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924595). Plan and actual-checker replay. |
| `cd4989af62df1f5579571c3d12ed85c990411c9c` | [release / DARH](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414727), [hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414743), [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414750), [M03](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414751), [M04](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414745). Exact 8+2 release collection. |
| `abebc1671c1b4ac2d4d04f76dc660290c9a52b1b` | [CFG / DARH](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52236804609), [hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52236804558), [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52236804594), [M03](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52236804578), [M04](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52236804581). Ten static image analyses, 640 stub residues, 2 positive/8 negative CFG controls and 2 digest rejections. |
| `f494eee52f2c050ae96cbe3af784cb30813ad0e7` | [DARH/capture](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370), [hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040448), [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040328), [M03](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040335), [M04](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040317). All seven DARH jobs green, including the previously outstanding max BIOS lane. |
| #149 `6a609415c47c6e62cf40ef5febd11963652b3328` | [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502256), [hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502253), [M03](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502275), [M04](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502283). Two BIOS/OVMF CPU lanes, two feature captures per firmware in each lane; 16-page minimum, 7328-byte post-init RSP depth, 3672-byte state-base depth, 3616-byte state size. **Separate** instrumented image and older gate; older logs not authenticated to rebuilt ELF bytes. |

The exact [DARH replay log](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/job/161618065125)
reports 48,600 matched Rust/Python decisions and TLC/Python agreements at
1,200 / 129 / 15,188 distinct v3/v4/v5 states. Six v5 mutated policies give
counterexamples and three witness invariants give reachability traces;
earlier inventory controls are 2 positive/21 negative, 256 combinations
(1 conditional review token, 255 blocked), not physical rights. Five
actual Python checker suites ran alongside these. Previous source tests
at dea89d8: 4+6+30 paging research and 5 PTE-field tests; 10 paging-mode
and 5 transition-stack tests per boot lane. Prior #149 fixture replay
(1004 geometries, 62 fit/942 rejected and six boundary witnesses) is not
a proof of reported object identity. No need to expand the abstract model.

### Overnight impediments and corrections

- Local environment lacked Rust, QEMU and xorriso; CI performed the
  build and actual default emulator captures. Morning analysis used
  retained artifacts, Python and binutils only.
- At the last overnight report max BIOS was still provisioning. This
  was pending, not a failed test. Its [actual completed job](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/job/161618064034)
  now reports both successful captures and two same-layout rejections.
- No unresolved failed CI in the three overnight heads. Prior work
  recorded and repaired a Rustfmt failure, a TLC grouping error, and a
  hygiene EOF failure (see draft body); none imply physical correctness.
- The 16 KiB full-entry proposal fails the proposed reserve; this is
  a substantive design blocker, not a CI failure.

## Exact default minimum-window analysis: new morning result

Offline `m06_retained_bounds.py` accepts only the four pinned capture
ZIP SHA-256 values, exact f494eee5 build manifest and exact default ELF
SHA-256 `80a96547350725d215f3e8fa28cbb8048012d5d38006496779980005771b86c3`.
All four archive digests checked. Also downloaded both exact-head
[research release](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/artifacts/18036826695)
and [#149 release](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/artifacts/18036960918)
ZIPs; verified archive SHA-256 and all ten ELF digests, and each ELF was
byte-identical to the preceding abebc1671 audited copy. Each capture ELF
matches the exact released default bytes. ISO/firmware hashes and tools
are captured in each image/build manifest, not ISO bytes.

| Capture archive (two launches each) | ZIP SHA-256 |
| --- | --- |
| [max BIOS 18035678875](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/artifacts/18035678875) | `4f47cff9899a7d539d2ff7bed86b132bce5d7d62c582dd4354ffba2c5f73f6ee` |
| [qemu64 BIOS 18035399981](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/artifacts/18035399981) | `4ed0288c7245b81154337cbeb758cbd73be0a7350fa3e0afa8dfe84e759cd466` |
| [max OVMF 18035643247](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/artifacts/18035643247) | `303fc9ff880122dbb2c2455a306ae9a73ab45c033b9c281e0281cd654d567055` |
| [qemu64 OVMF 18036452264](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52262040370/artifacts/18036452264) | `dde259c7754fdee7d4bb73ebc0f97e88427dfc9f6a905f3fac8aa322d00e332c` |

Reproduce from the research checkout with these four named ZIPs in a
directory (retention 14 days; retain privately if authorized):

    python3 research/darh/m06_retained_bounds.py /path/to/archives

The independent iterative decoder does not import the collector. It
reconstructs all reachable leaves from raw table files, compares complete
leaf tuples (including paths and permissions), reconstructs serial from
same-connection QMP ring responses, checks UUID/order/pause/CR3, and
cross-checks all listed role translations and aliases. It consumes the
collector's boot-map rows for interval classification; the previous
capture and replay decoded the underlying live Limine metadata. This is
not independent firmware authority or complete architectural validation.

Default exact ABI: at `kernel_entry` the five pushes and sub rsp,0xe40
consume 3688 B. At ffffffff80000b04 RBX samples that RSP, reported by
serial. ffffffff80000ca0 supplies RSP+0x20 as the hidden result buffer to
check_boot_memory; on return ffffffff80000caa/0caf load two scalar words
at offsets 0x20 and 0xe38. The call then pushes 8 B and run_kernel pushes
RAX (8 B). At all eight observed READY halts RIP=ffffffff80000d51,
HLT=1, CPL=0, IF=0; paused RSP+16 matches early RSP and RBX. Re-disassembled
the pinned ELF and checked the exact instruction sequence. Under the
previous CFG's intact-control-flow and balanced-call assumptions, infer
entry RSP = paused RSP + 3704, top = entry RSP+8, minimum
`[top-65536,top)` (feature source minimum convention including slot).
This is a **conditional reconstructed default minimum**, not observed
entry RSP, actual allocated size, or return-slot byte contents. The
aggregate result storage at early RSP+0x20..+0xe40 spans 3616 bytes,
within that window; it is not a live memory-content read or proof a
materialized KernelState survives at that address. #149's explicit
address-taking probe is independent evidence with different compiler
layout. Source state remains on inherited stack; no last-use handoff.

| Lane (both launches same within lane) | Inferred minimum physical half-open interval | Inferred aggregate result interval | Leaf sizes in minimum | Initial / remaining pool pages |
| --- | --- | --- | --- | ---: |
| max BIOS | 0xff85000..0xff95000 | 0xff941b0..0xff94fd0 | 4 KiB | 65081 / 65079 |
| qemu64 BIOS | 0xff85000..0xff95000 | 0xff941b0..0xff94fd0 | 4 KiB | 65081 / 65079 |
| max OVMF | 0xbfd0000..0xbfe0000 | 0xbfdf1b0..0xbfdffd0 | 2 MiB | 1792 / 1790 |
| qemu64 OVMF | 0xbbd0000..0xbbe0000 | 0xbbdf1b0..0xbbdffd0 | 2 MiB | 1792 / 1790 |

Results: eight offline capture replays; 11,788 reachable leaf observations
(1522 per BIOS and 1425 per OVMF), 128 minimum-window page observations
and 80 table-frame observations (not unique across launches), 408 listed
role byte-interval checks; all 24 GDT/IDT/TR base+limit extents matched
exact ELF symbols. Each minimum page translates contiguously through
HHDM, supervisor RW with NX clear, uniquely covered by one complete
kind-5 descriptor; no overlap with initial pool, table frames or listed
static/loader role intervals. Each minimum page and reachable table frame
has one physical alias interval in this captured root; this is not global
alias freedom or absence of unlisted owners. All 80 table frames lie
wholly in kind 5 and outside numeric pool. All 80 LOAD interval checks
have alternate supervisor RW/NX-clear alias; do not claim general W^X
from primary ELF permissions. QEMU captured eight same-layout envelope
rejections (two per pair); actual identical serial and root/layout
equality confirmed for every pair.

Ten targeted negative controls per capture (80 total): wrong halted RIP,
missing early RSP, missing interior leaf, read-only stack leaf, overlapping
pool, wrong region kind, wrong physical backing, partial map descriptor,
overlapping role, missing raw root. They alter only host-side records.
Syntax check and all eight replays passed. These are not 80 device tests.

## Capacity disposition and next increment

[Exact CFG audit](M06_RELEASE_CFG.md): conditional full-entry estimates
13,128 / 16,248 / 19,864 B for default / research feature / #149 feature.
Adding provisional 128 B synchronous frame/stub allowance and 4096 B
reserve rejects 16 KiB from entry in all three. Default current
run_kernel graph 56 B, descriptor 248 B; single exception stub descent
after hardware frame <=23 B. No budget for actual future shim, copied
state, different register spills, NMI/nesting, guard faults, or changed
allocator use. Do not add state bytes to sampled depth, nor treat
unoccupied-looking mapped space as available. The post-init handoff
proposal remains preferable to carrying early init onto 16 KiB; its
implementation requires separate approval.

Earliest remaining C work: obtain the **actual** Limine allocation bounds
and adjacent owners using the verified bootloader source/allocation
contract and a matching entry trace (the default minimum inference is
not that); verify source/ABI stable placement of the full state including
retained map and allocator, last use, explicit descriptor/IST/fault
routes and CPU limits. Extend same-launch **read-only** review collector
to matching feature or separately approved #149 build, preserving exact
image identity and all role extents. The default collector did not read
a live state object or its dummy return slot. Do not change production
guest, safety gates or #149 to accomplish this. Then model candidate
translations offline only, derive expected backing independently, deny
unknown owners/aliases and stale scope. An inherited graph is not a
candidate-root comparison or authority to allocate/zero/retire.

## Hands-on checklist (later; preparation, no execution today)

Before any hardware session, obtain separate approval for a specific
non-production x86-64 test target and scope, recoverability and read-only
diagnostic procedure. Do not run a transition or reclamation experiment
on Brittney's laptop.

- [ ] Pin source commit, toolchain/target/profile, Limine archive and
  exact boot binaries/ISO/firmware hashes; archive raw per-launch capture
  ID, serial and metadata and distinguish emulator from hardware.
- [ ] Identify machine/CPU model, stepping/microcode, CPUID address widths,
  NX/1GiB/LA57/PCID/SMEP/SMAP/PGE/PKE and actual control-register state,
  firmware version and UEFI/Secure Boot settings, RAM map and reserved
  firmware/MMIO/ACPI owners. Unknown or inconsistent fields stop review.
- [ ] **QEMU first (separate evidence):** entire default/feature × BIOS/OVMF
  × max/qemu64 scope, one immutable release per lane; same-launch entry
  and stable pause, exact stack allocation extent/backing and full
  KernelState lifetime. Repeat descriptor/IST and fatal fault evidence
  matrix (UD/GP/PF/DF and protection cases) including missing UEFI coverage;
  no new guest writes under this review scope. Fixtures must reject missing
  interior pages, aliases, mixed captures, partial ranges and zero identities.
- [ ] **Actual hardware read-only evidence:** confirm the bootloader's
  actual stack allocation provenance and full owned extent; reconcile
  CPU, firmware and memory-map evidence, actual descriptor/IST/fault routes,
  physical backing and permissions with exact binary. QEMU TCG does not
  establish hardware accessed/busy, instruction-fetch or delivery semantics.
  Any new hardware fault-injection/diagnostic instrumentation requires a
  separately reviewed plan and approval, not automatic execution.
- [ ] Demonstrate single enforced allocation authority, disjointness of
  all real owners (including firmware, old root descendants, live
  stack/state), candidate backing, complete mapping survival/permissions,
  and policy for direct-map aliases. Candidate frame initialization and
  kernel implementation changes are **not approved here**.
- [ ] Verify last use, CPU/TLB/PCID/global invalidation and quiescence,
  interrupt/NMI/SMP and any DMA/IOMMU/device participants. Unknown
  participants deny retirement; generic reclamation stays unsupported.
- [ ] Independent review of exact artifacts and intended implementation,
  actual conservative stack/IST margin and failure-before-write test
  results; #110 Section D explicit maintainer decision required before
  any privileged transition. Missing evidence = blocked.

No equipment, device or hands-on testing was performed. No approval or
reclamation authority is conveyed by this ledger.
