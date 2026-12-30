# M06 exact-release RSP control-flow and static extent audit

2026-12-27/28; draft #150 research only. Section D of #110 remains blocked.
This extends the [release stack audit](M06_RELEASE_STACK_AUDIT.md).
No kernel behavior, safety gate, page table, stack or physical memory was
changed; #149 is separate and unmerged.

## Exact input evidence

Before analysis, rechecked #150 at
`cd4989af62df1f5579571c3d12ed85c990411c9c` and #149 at
`6a609415c47c6e62cf40ef5febd11963652b3328`: both still open drafts,
no submitted reviews, threads or PR conversation comments. Five #150
workflows and four #149 workflows all completed successfully. #110's
December 26 stop remains controlling. Re-read the stack lifetime, capture
identity and UEFI contributor reports linked there.

- [Research/149 release run](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414727),
  [research job](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414727/job/161465554868),
  [probe job](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414727/job/161465554519).
- [Research ELF archive](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414727/artifacts/18016429533),
  SHA-256 `af6fd11bd48c085f743bb312f6de7dd3c18cd12833822ee36c18acbac5a1b884`.
- [Probe ELF archive](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414727/artifacts/18016069783),
  SHA-256 `f10d3135ad8b44a2a7c8afb52028bd170deaf2dec09e6fc5240e0b13ef3239a3`.
- [Hygiene](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414743),
  [memory](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414745),
  [boot](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414750),
  [exceptions](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52214414751).
  [Independent #149 boot CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52066502256).

Recomputed both cached archive hashes against freshly queried artifact
metadata, extracted separately, verified all 10 embedded kernel ELF
SHA-256 values; 9 unique bitstreams (default twins identical). Re-generated
disassembly and symbols locally using GNU Binutils 2.44. Artifact identity
records specify Rust 1.90.0 (1159e78c4747b02ef996e55082b704c09b970588),
LLVM 20.1.8 and exact source/tree. No local Rust or QEMU installed. These
are newly built ELFs from the prior release-evidence job, not authenticated
against the separately booted CI ISOs.

## Narrow independent binary verification

`m06_rsp_cfg.py` is an independent, deliberately SHA-pinned audit, not a
general x86 disassembler or implementation-specific kernel tool. Python
is used only for offline inspection of already built ELF bytes, with GNU
objdump/nm and the standard library, independent of Rust code generation
and the DARH model. No new runtime dependency. It refuses a new or
modified binary until its transfer/stack assumptions are independently
reviewed. It explores both outcomes of conditional branches, even if
some combinations are impossible; states are (instruction address,
RSP depth from aligned top, explicit call/return context). Balanced
returns, call-site alignment, stack-growth limits and unknown instruction
or transfer refusal are checked. Fixed-point revisits terminate stable
loops. This accounts for RSP changes, not arbitrary memory alias dataflow.

Exact-image manual resolutions (no dynamic instruction execution):

- Direct calls, returns, tail jumps and push/sub/pop/add instructions
  are accounted for. The GDT's same-CPL far return follows two explicit
  pushes, rejoins the verified LEA target, consuming 16 bytes; this is
  a normal successful descriptor-install assumption, not a fault proof.
- The writable ELF GOT slot for every indirect call contains the address
  of the local leaf memcpy; resolve the register-loaded GOT calls in
  feature builds using the adjacent straight-line instructions, and
  assume ABI-preserved RBPs/R15s and unchanged GOT at run time. memcpy
  uses REP MOVS with RDI/RSI/RCX, not RSP. Pointer targets/lengths still
  require separate verification.
- The two read-only jump tables are at ffffffff800030d8 (five slots for
  valid BootMapError representations) and ffffffff80003100 (nine slots,
  unsigned reporter index checked against eight). Read and follow their
  actual ELF words. The first assumes an intact valid Rust enum,
  not arbitrary corrupted result bytes. All targets resolve to decoded
  instruction addresses. The NX build's indirect jump goes to the known
  data canary ffffffff80005000, whose first two ELF bytes encode UD2;
  treat as a fault boundary under the expected NX or UD route, not an
  instruction graph through writable data.
- Pinned [Rust target definition](https://github.com/rust-lang/rust/blob/1159e78c4747b02ef996e55082b704c09b970588/compiler/rustc_target/src/spec/targets/x86_64_unknown_none.rs)
  sets `disable_redzone: true`, inline stack probes, panic abort,
  soft-float ABI. Repository Cargo settings do not override red-zone.
  No literal negative RSP memory operands in the ten disassemblies.
  This does not rule out an alias-derived below-RSP access.

All 10 executions finished within the explicit exploration limits with
no unresolved reached control-transfer or modeled RSP adjustment, no
unbalanced return or misaligned call. Results are conditional on valid
memory, intact stack/register/control data, correct decode and the manual
resolutions; over-approximate branches are not observed execution.

| Exact rebuilt profile | Entry RSP depth upper estimate (B) | Explored entry states | Entry PCs | Call sites | Standalone run_kernel depth estimate (B) |
| --- | ---: | ---: | ---: | ---: | ---: |
| #150 default | 13128 | 2822 | 1672 | 34 | 56 |
| descriptor-evidence | 13128 | 3713 | 2563 | 34 | 248 |
| fault-df | 13128 | 2846 | 1696 | 34 | 56 |
| fault-nx-exec | 13128 | 2912 | 1643 | 38 | 56 |
| fault-pf | 13128 | 2842 | 1692 | 34 | 56 |
| fault-ro-write | 13128 | 2907 | 1757 | 34 | 56 |
| fault-ud | 13128 | 2819 | 1669 | 34 | 56 |
| transition-stack-smoke | 16248 | 3668 | 2304 | 42 | 56 |
| #149 default | 13128 | 2822 | 1672 | 34 | 56 |
| #149 transition-stack-smoke | 19864 | 3987 | 2339 | 51 | 56 |

Every entry peak above is 32 bytes deeper than the earlier success-path
estimate (13128 vs 13096, 16248 vs 16216, 19864 vs 19832): the graph
allows a slice-index panic path while initial_frame_pool's frame is live,
then panic_fmt and the abort handler. It even permits that path in the
second call to initial_frame_pool despite the earlier one-shot permit.
It is a conservative **RSP** graph estimate, not a measured high-water
mark, proof of path feasibility, or bound on all stack memory references.
For #149 the feasible modeled success-chain depth alone already exceeds
16 KiB by 3448 bytes. No inference of actual overflow under Limine's
64 KiB minimum inherited window.

The standalone run_kernel calculation starts with a hypothetical 8-byte
entry return slot (same as an ABI-aligned call from a fresh top), not
the actual placement on the inherited stack. It excludes caller storage
and any new relocation/ownership implementation. Its highest branch is
a panic through the slice check; descriptor-evidence has 192 additional
prologue bytes. In run_kernel's descriptor build SGDT/SIDT use RSP+0xe
and RSP+0x18, and the four 32-byte tuples at RSP+0x28..0xa8 are within
the 0xa8 allocation (loop counts up to four). Default and feature code
check two scalar words in RDI/RSI, not a relocatable KernelState ABI.
The current caller's backing/RSP remains live indefinitely. For #149,
the two local materialization memcpy lengths 0x218 + 0xc08 reconcile
with the 3616-byte source state and emitted extent; this is not a
future state-location contract.

All four installed fatal stub paths were walked for each of sixteen
possible incoming RSP residues (640 separate stub graph executions over
ten ELFs). Maximum additional RSP descent from the hardware-set RSP
was 23 bytes (up to 15 alignment + 8 call return address), including
reporter graph. No reporter calls or stack adjustments; no handler
returns. This excludes CPU-pushed frames, interrupt delivery failures,
NMI, nested faults, pre-IDT events and hardware/cache effects.
The DF path selects IST1; its separate 16 KiB static extent must be
mapped and verified, including partial pages. No general fault recovery
or resumable interrupt contract.

Using the earlier *proposed* 128-byte synchronous frame/stub allowance
and 4096-byte reserve, conditional entry RSP estimates plus allowance
would leave 3128, 8, and -3608 bytes respectively before reserve for
default, research feature, and #149 feature. Even the ordinary default
full-entry route fails that margin. The standalone current post-init
graph's largest 248+128 = 376 B is encouraging for a **post-init**
handoff, but not a capacity decision: it excludes the future ABI shim,
stable state storage and any additional allocator/map use, alias-based
stack accesses, unsupported nesting, guard/mapping and candidate
physical authority. Require a new exact implementation build (separate
approval), verified lifetime and backing, and high-water observation.
Do not change the stack gate or reclaim anything.

## Executed controls

Run from a checkout of this research branch with Python 3.10+ and GNU
objdump/nm. Extract both published zip archives separately, verify
archive digests against GitHub metadata and `ELF.SHA256` in each profile.

    python3 research/darh/m06_rsp_cfg.py --self-test
    python3 research/darh/m06_rsp_cfg.py default /path/research/default/kernel.elf
    python3 research/darh/m06_rsp_cfg.py transition-stack-smoke /path/research/transition-stack-smoke/kernel.elf
    python3 research/darh/m06_rsp_cfg.py probe-149 /path/probe/transition-stack-smoke/kernel.elf

Use names in HASHES for other profiles. Local: 2 positive CFG controls,
8 negative controls rejected (dynamic RSP change, unknown edge,
misaligned call, unmatched return, literal below-RSP access, growth
cycle, unsupported IRET); separately two digest-negative cases rejected
(one changed byte, one wrong profile). Ten image executions completed.
Python syntax compilation passed. No new Rust build, live emulator or
hardware test performed here; these are host-only analyses of prior
CI-built bytes. The script is not wired into a production or required
safety gate. Exact old digests intentionally require a fresh review on
new ELF bytes rather than silently learning them from the input.

## C preparation: independent static virtual extent source

The ELF and symbol table, rather than boot serial, provide independent
expected virtual intervals for the kernel-image part of inventory.
Re-read each ELF's three PT_LOAD rows via readelf and named statics via
nm. File/virtual extent is not yet physical provenance; LOAD flags are
ELF intent, not effective PTE permissions. The numbers below are virtual
4 KiB pages touched, *not* measured physical frames or page-table leaves.

| Profile | RX pages | R pages | RW pages | Total |
| --- | ---: | ---: | ---: | ---: |
| Both default, descriptor, DF, PF, UD | 3 | 1 | 6 | 10 |
| NX fault | 3 | 1 | 8 | 12 |
| RO-write fault | 3 | 3 | 6 | 12 |
| Both transition-stack-smoke | 3 | 1 | 12 | 16 |

RX begins ffffffff80000000 and R begins ffffffff80003000 in all images;
RW begins ffffffff80004000 except RO-write (ffffffff80006000).
Use exact p_memsz, not only the page count. The critical default static
roles are TSS at ffffffff80004000 (104 B), IST1 at ffffffff80004070
(16384 B), GDT at ffffffff80008070 (40 B) and IDT at
ffffffff80008098 (4096 B). Thus default IST1 touches **five** pages,
IDT touches **two**, and IST1's final page also contains GDT and IDT.
These cannot be treated as separate whole-page owners. Both feature
ELFs move IST1 to ffffffff80005000 (four pages), GDT to
ffffffff80009000, IDT to ffffffff80009028 (two pages), and the BSS
transition stack to ffffffff8000b000 (four pages). TSS retains its base.
Descriptor evidence must not substitute another build's addresses.
Independent expected ranges must include the exact LOAD coverage,
request statics, GOT and all code/fault stubs, even if roles overlap
inside a single permitted segment. Current private static BSS probe
does not prove an active transition stack or its physical ownership.

Missing: authenticated same-launch ELF/ISO and active physical backing,
inherited root and all descendant table frames, effective permissions,
aliases, Limine stack including actual live state, boot map/response
objects, allocator reservations and other owners. These cannot be
derived from a static ELF. Next batch: direct read-only capture under
one launch (BIOS then OVMF, each pinned CPU/configuration) with exact
ELF/ISO identities and independent role sources. Enumerate reachable
four-level table frames including large-leaf handling and dedup, reject
unavailable/unsupported/malformed rows; separate same-session QMP
serial provenance and same-layout substitution negatives. This is
evidence for inherited mappings only; no live page changes, root change,
stack transition, physical actions, or reclamation. Keep #110 blocked.
