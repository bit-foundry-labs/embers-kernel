# M06 release-image stack lifetime and capacity: evidence acquisition

2026-12-27; review-only on draft #150. Neither the static stack probe nor a
successful ELF build authorizes a stack switch. Section D of #110 stays
blocked. #149 is independent, unmerged and unchanged.

## Verified baseline and missing artifacts

Re-read #110's December 26 checkpoint and the contributor stack, capture
and UEFI reviews. #150 was open/draft at
`dea89d84173627a37dc651f8e424b06ee91217a4`, #149 open/draft at
`6a609415c47c6e62cf40ef5febd11963652b3328`; both based on
`cdb2507fc051ebd367aad70871508d08f5313574`. Review submissions and inline
threads empty for both. All five #150 workflows and all four #149 workflows
completed successfully; #150 [host](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924671),
[hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924555),
[boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924643),
[memory](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924595),
[exceptions](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924565).
These are historical exact PR-head-associated CI runs, not local reruns or
independent reviews. GitHub PR workflows may checkout a merge commit.

Read the actual #150 memory job
[161393415883](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52191924595/job/161393415883)
and both boot job logs. Rust host tests: 22 memory, 32 ledger, 28
provenance, 3 standalone boot gate, 36 registry, 46 shared pool,
4 page-entry, 6 page-walk, 30 integration, 5 PTE-field; separately
10 lifetime-model tests. Each #150 boot lane passed 10 paging-mode,
4 page-entry, 6 page-walk, 30 integration, 5 transition-stack tests and
the Python QMP checker self-test. Page-research suite is repeated across
jobs, not independent evidence. Thus the A.2 Rust checks already ran in CI.
The production permit is acquired before reading Limine in
`boot_memory::initial_frame_pool`; the standalone three-test gate
is not that production gate. Numeric frame-pool construction/accounting
and the optional ownership-smoke path do not establish a complete live
owner/borrower registry.

Read both [#149 boot jobs](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502256):
[max](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502256/job/160991222401),
[qemu64](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502256/job/160991222103).
Each ran the BIOS and OVMF feature-stack QMP inspection and reported
16 covered 4 KiB units, irrespective of the page-table leaf size. Each
reported post-init depth 7,328, state base depth 3,672 and size 3,616
bytes; state end 56 bytes below top. Duplicate lines in logs are not
additional launches. This corrects the earlier uncertainty about #149
UEFI probe coverage; it does not cover the full UEFI exception matrix.
Default #150 has no #149 post-init probe.

Artifact enumeration of both boot runs returned only two log bundles
per run, not retained ELFs, ISOs, disassembly or image hashes.
Therefore the exact previously booted executable bytes cannot be audited
here or equated with a rebuild. Source review used 14 fetched files at
the exact #150 head with Git blob SHA-1 independently recomputed over
their bytes. No local Rust, rustup or QEMU executable available.
GNU objdump/readelf/nm are available but cannot disassemble absent ELF.

## Source-level lifetime and stack accounting

Source anchor is the #150 baseline above; links are pinned:

| Phase | Source / dependency | Machine-code evidence still needed |
| --- | --- | --- |
| Entry | [main.rs 174–197](https://github.com/bit-foundry-labs/embers-kernel/blob/dea89d84173627a37dc651f8e424b06ee91217a4/rust-kernel/src/main.rs#L174-L197). Feature shim moves RSP to RDI and jumps; default entry is extern C. No new stack. | ELF entry and shim instructions, 8-byte dummy slot, alignment and actual return/spill offsets. |
| Install / sample | [arch.rs](https://github.com/bit-foundry-labs/embers-kernel/blob/dea89d84173627a37dc651f8e424b06ee91217a4/rust-kernel/src/arch.rs) installs tables/IST1, includes two pushes and far return; main samples paging controls. | Account for transient 16-byte pushes, all callees or inlined work, any earlier fault before IDT installation. |
| Memory init | [boot_memory.rs](https://github.com/bit-foundry-labs/embers-kernel/blob/dea89d84173627a37dc651f8e424b06ee91217a4/rust-kernel/src/boot_memory.rs) copies up to 128 three-u64 regions, validates and selects pool; [main.rs 405–552](https://github.com/bit-foundry-labs/embers-kernel/blob/dea89d84173627a37dc651f8e424b06ee91217a4/rust-kernel/src/main.rs#L405-L552) constructs allocator, preserves metadata, checks provenance. | Array alone represents 3,072 bytes of region payload; not necessarily a distinct live 3,072-byte stack slot. Resolve compiler-generated copies, temporaries, spills, sret/other hidden ABI arguments, and overlaps. |
| Handoff | [main.rs 275–293](https://github.com/bit-foundry-labs/embers-kernel/blob/dea89d84173627a37dc651f8e424b06ee91217a4/rust-kernel/src/main.rs#L275-L293) moves a locally constructed [KernelState](https://github.com/bit-foundry-labs/embers-kernel/blob/dea89d84173627a37dc651f8e424b06ee91217a4/rust-kernel/src/kernel_state.rs) into nonreturning run_kernel. Internal function uses Rust ABI, not an extern C contract. | Resolve inlining, tail calls, last loads and any aliases in this exact ELF. Contributor's older build read two words before call; that is not this build or a future lifetime contract. |
| After handoff | run_kernel checks copied map and reservation, emits serial; conditional descriptor/stack/fault paths; READY then cli/hlt loop. Panic abort, no source-level unwind. | Calls/returns of serial helpers, compiler builtins, fault stubs and reporter, saved registers, any indirect or tail jumps. The terminal loop retains inherited RSP indefinitely. |
| Fault | arch.rs global nonreturning stubs use current stack for #UD/#GP/#PF; #DF has separate IST1. main.rs 628–661 reports via serial/hex then halts. | Include hardware frame, alignment, call return address, reporter and callee paths. No resumable handler, NMI gate or supported nested-IRQ policy; CLI alone cannot suppress NMI or synchronous faults. |

No source-level ownership move can serve as a physical last-use witness.
The proposed boundary remains *after* expensive memory init, with explicitly
owned state storage, reviewed no-return ABI and no return/back-reference
to the old stack. Any actual design will need a new exact production ELF;
current binaries do not perform that handoff.

## Conservative budget worksheet (proposal, not acceptance)

Use 16,384 usable bytes only if independently mapped and guarded; require
a guard outside the usable span. A guard is not currently proven. For
initial feasibility reserve at least 4,096 bytes (25%) of that capacity
as unexplained contingency, **not** permission to absorb unknown paths.
This margin is a review proposal, not an established kernel requirement.
For a supported synchronous #UD/#GP/#PF path, provisionally reserve 128
bytes for the architecture/stub boundary alone: conservative 48-byte
long-mode hardware frame including error code and saved stack fields,
up to 15 bytes of hardware alignment, up to 15 of stub alignment, 8-byte
call return address, rounded up. Confirm frame layout against CPU
architecture and actual stub/ABI before using it; #UD lacks an error
code. Do not count those bytes again in the reporter's stack accounting.
Budget #DF separately from IST1 top; do not rely on #DF to rescue a
guard violation. Any nested failure, NMI or unsupported delivery route
requires explicit handling/stop, not a guessed extra frame count.

For a 16 KiB proposal:

- 16,384 - 4,096 - 128 = 12,160 bytes for the **combined** supported
  ordinary path at its interruption point, entry/ABI overhead, and fault
  reporter/callee path including compiler spills. This is a review limit,
  not a computed upper bound. If unsupported nesting is possible, block.
- Contributor's 16,216-byte full-entry-path lower bound leaves only
  168 bytes before any margin. Under the proposed 4,096-byte margin it
  already exceeds the combined limit by 4,056 bytes, even before counting
  a separate reporter. Reject a from-entry 16 KiB proposal on this evidence.
- #149's 7,328-byte post-init depth includes its local state and helper
  frame effects; it is neither peak nor cost of a prospective new stack.
  Never add 3,616 to it or assign the remaining bytes as assured capacity.

For the exact ELF, enumerate reachable functions/basic blocks from entry
and all installed fault stubs. Track worst downward RSP at each edge,
including implicit pushes/calls, alignment, red-zone usage, dynamic stack
changes and stack memory operands below RSP; join only compatible RSP
states, resolve tail jumps, compiler-generated memcpy/memset, recursion
and indirect targets explicitly. A function's prologue allocation alone
is insufficient. Report the deepest *simultaneously active* chain rather
than adding every function's local allocation. Overlay the reporter path
at the largest supported interruptible depth; unknown bounds remain
blocked. Keep source-level retained-object lifetime separate from this
per-image numeric bound. An instrumentation build or a future handoff
implementation must repeat the analysis, not inherit these numbers.

## Obtain the actual binary inputs

New independent research-only `m06-release-evidence` job in DARH workflow,
restricted to PR #150, checks out the exact PR head and the pinned #149
source in distinct jobs. It builds unmodified release ELFs using existing
`make rust-check` and pinned Rust 1.90.0/x86_64-unknown-none; default and
transition-stack-smoke separately at both heads, plus descriptor-evidence
and five individual fault profiles on the research head. Each build is
copied before the next overwrites the target path. Capture commit/tree,
toolchain, configuration hashes, ELF SHA-256, ELF program/section/symbol
headers, symbols and complete disassembly, plus a deliberately incomplete
stack instruction index to accelerate manual review. Existing profile
settings are panic=abort, LTO, codegen-units=1, static relocation with the
existing linker script. Do not infer red-zone policy from Cargo alone;
verify target ABI and emitted code.

The proposed job does not add an implementation dependency, alter an
existing gate, package an ISO, run a guest or modify kernel source.
It is an evidence collector, not a static bound checker. Artifacts are
new builds, not proof of byte equality with the earlier boot runs.
The pinned Limine archive/revision comes from make_iso.sh; no Limine
execution. Locally YAML parsing and bash syntax checks passed; actual
build/collection requires returned CI evidence. Once available, retrieve
artifact bytes and verify embedded digest; if inaccessible, use exact
stdout excerpts only and mark missing full-disassembly coverage.

Next earliest unresolved item: inspect release artifacts, derive actual
RSP/call/spill chains per profile and record explicit unknowns. Then
independent full inherited mapping inventory and same-launch serial/QMP
provenance (including same-layout substitution); keep descriptor and
stack build addresses separate. Later same-launch tests must bind the
ELF and ISO that were actually booted, not a newly built ELF's hash.
No physical tests tonight, no write/reclaim authorization.
