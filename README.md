# Embers Kernel

**An open-source, Rust-first microkernel research project for AI-oriented operating systems.**

Embers boots a freestanding Rust `no_std` kernel on x86-64 in QEMU. It handles early CPU exceptions and tracks physical frames. **The next milestone is taking ownership of paging.** Today, the kernel still runs on the stack and page tables supplied by Limine, the bootloader.

We're investigating what the kernel should control when applications and AI agents compete for CPU time, memory, and eventually accelerator resources. The aim is a small, predictable enforcement layer: capability-based authority, explicit resource budgets, isolation, and measurable performance.

**This is a research effort, not a working general-purpose operating system or a benchmark-proven AI-optimized kernel.**

[Research Atlas](docs/research/ARCHITECTURE_MATRIX.md) · [Obsidian research bridge](docs/research/OBSIDIAN_BRIDGE.md) · [Start learning](docs/learning/README.md) · [Validation Lab](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site) · [Contribute](CONTRIBUTING.md) · [Research roadmap](docs/CONTRIBUTOR_ROADMAP.md) · [Open issues](https://github.com/bit-foundry-labs/embers-kernel/issues) · [Contributor launch milestone](https://github.com/bit-foundry-labs/embers-kernel/issues/24)

## Independent reviewers wanted

**Our current priority is Milestone 06 (M06): taking ownership of paging without losing access to live kernel state.** M06 is Embers' own roadmap label, not a standard industry term. Embers still uses Limine's page tables. Before replacing them, we need evidence that page-table frames are accounted for, the old stack stays live through its last use, and every required mapping will survive the transition.

[Review gate #110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) · [Run the kernel](#boot-embers-in-headless-qemu) · [Start with a host test](#try-a-test-without-booting-qemu) · [Open PRs](https://github.com/bit-foundry-labs/embers-kernel/pulls)

### Pick a current review task (December 29, 2026)

| If you know… | Review target | What would help |
| --- | --- | --- |
| Rust or x86-64 stack layout | [#155](https://github.com/bit-foundry-labs/embers-kernel/pull/155) | Review one-time static initialization, unsafe invariants and exception/UEFI stack bounds. |
| Rust allocators or formal verification | [#152](https://github.com/bit-foundry-labs/embers-kernel/pull/152) | Help complete the remaining bounded constructor proofs and duplicate-slot negative control. The 408 concrete constructor cases now pass. |
| QEMU, paging or adversarial tests | [#150](https://github.com/bit-foundry-labs/embers-kernel/pull/150), [#151](https://github.com/bit-foundry-labs/embers-kernel/pull/151) | Find a missing owner or mapping in the raw-map oracle, or compare it with the live registry census from the same boot. |
| OS architecture | [#110, Section D](https://github.com/bit-foundry-labs/embers-kernel/issues/110#d-hardware-writing-gate-blockers-remain-until-demonstrated-reviewed-and-approved), [paging contract](docs/PAGING_TRANSITION_V1.md) | Pick one live object (code, stack, allocator or exception state) and identify what must remain mapped under both roots. |

Three M06 research drafts (#150, #151 and #152) and contributor PR #155 remain open. #151 is stacked on #150; #152 is independent. #149 has already merged.

A useful first contribution can be a small source review, a reproducible test or a correction to an assumption. Share the result on the relevant PR or [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110). Use QEMU, not physical hardware. No privileged page-table writes, CR3 changes, stack switches or frame reclamation are authorized.

### Try a test without booting QEMU

With Make and Python 3.10 or newer installed, run this from the repository root.

```bash
make rust-active-pte-test
```

Look for `PASS` and `no live QEMU`. In [`self_test`](scripts/check_active_pte_qmp.py), find the `huge` fixture. Why does the inherited stack check accept a 2 MiB page while the ELF check rejects the same mapping? Compare the calls to `walk_4k_only` and look for `allow_stack_2m`.

## Research challenges

Pick one question and share a result someone else can reproduce. The time estimates cover a first pass.

| Challenge | Starting point and reading | First contribution |
| --- | --- | --- |
| Follow the boot sequence (beginner, 1–2 hours) | [#89](https://github.com/bit-foundry-labs/embers-kernel/issues/89) and [Rust boot notes](rust-kernel/README.md) | Coordinate with the existing volunteer and verify one step in the [boot trace](#learn-by-contributing). |
| Test capability revocation (intermediate, 2–4 hours) | [#14](https://github.com/bit-foundry-labs/embers-kernel/issues/14), [model (#111)](https://github.com/bit-foundry-labs/embers-kernel/pull/111) and [seL4 capabilities](https://docs.sel4.systems/Tutorials/capabilities.html) | Describe what should happen to an operation admitted just before revocation. Identify the assumption that determines your answer. |
| Challenge the scheduler (intermediate, 2–5 hours) | [#4](https://github.com/bit-foundry-labs/embers-kernel/issues/4), [baselines (#119)](https://github.com/bit-foundry-labs/embers-kernel/pull/119) and [OSTEP scheduling](https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched.pdf) | Extend the [dispatch tests](experiments/scheduler-baseline/tests/dispatch_oracle.rs) with a partially funded job. Predict which job runs when its budget expires. |
| Check a firmware difference (advanced, 3–6 hours) | [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110), [boot workflow](.github/workflows/rust-boot.yml) and [UEFI report](https://github.com/bit-foundry-labs/embers-kernel/issues/110#issuecomment-7964777253) | Compare the initial allocator pool under BIOS and OVMF at the same RAM size. Report the selected range and which memory descriptor limits it. |
| Turn a paper into an experiment (research, 2–4 hours) | [#4](https://github.com/bit-foundry-labs/embers-kernel/issues/4), [research roadmap](docs/CONTRIBUTOR_ROADMAP.md) and [USENIX OSDI proceedings](https://www.usenix.org/conferences/byname/179) | Pick a resource policy, name a deterministic baseline and describe a measurement that would contradict the paper’s prediction in Embers. |

## Validation Lab

[Follow the project roadmap](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#project) from Rust boot to isolated services and AI workload experiments. Dates are provisional. The [reading list](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#library) pairs research sources with practical questions.

[![Historical bootstrap stack snapshot for commit e6ad1980](docs/assets/validation-lab-preview.svg)](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#overview)

The preview is a historical QEMU snapshot pinned to [`e6ad1980`](https://github.com/bit-foundry-labs/embers-kernel/commit/e6ad1980d6cab651bfea005fb621aa02e024a012), not the current M06 state or a claim that hardware or protocol decisions are settled. See the [validation runs](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#runs) for the snapshot evidence and the current reviewer checkpoint above for newer results.

- [Review queue](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#reviews): inspect source and share reproducible findings on the linked GitHub issue. Use [private reporting](SECURITY.md) for suspected vulnerabilities.
- [Research map](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#research) and [GitHub activity](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#github): explore research questions and repository updates separately from the tested snapshot.

## The engineering idea

We are designing a small, capability-based microkernel. Each resource operation should require explicit authority. A scheduling suggestion cannot grant that authority. If a policy service stops responding, the kernel should still have a deterministic way to allocate CPU time.

The [policy model](experiments/rust-policy-guard/) and [scheduler experiments](experiments/scheduler-baseline/) let contributors test those rules on a host before any privileged implementation. Embers Kernel is independent of Emberglass OS.

## Where the code actually stands

The default branch **boots a freestanding Rust `no_std` kernel in headless QEMU** and includes early exception handling and physical-frame bookkeeping. It is not yet a protected microkernel.

| Milestone | On `main` | Evidence |
| --- | --- | --- |
| M02: Rust boot | Limine loads the ELF, bounded COM1 diagnostics, `READY` | [#26](https://github.com/bit-foundry-labs/embers-kernel/pull/26) |
| M03: CPU exceptions | Kernel GDT/TSS/IDT; deliberate #UD, #PF and #DF QEMU tests | [#27](https://github.com/bit-foundry-labs/embers-kernel/pull/27) |
| M04: memory map | Validate Limine descriptors; bounded, unique physical-frame accounting | [#28](https://github.com/bit-foundry-labs/embers-kernel/pull/28) |
| M05: frame ledger | Fixed-capacity symbolic owners, cross-owner rejection and **permanent quarantine** | [#29](https://github.com/bit-foundry-labs/embers-kernel/pull/29) |
| M06 in progress | Read-only checks of inherited mappings, stack backing, descriptor tables and feature-only stack placement | [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) tracks the conditions for replacing the page tables. |

### What changed in December 2026

[crichalchemist’s UEFI test](https://github.com/bit-foundry-labs/embers-kernel/issues/110#issuecomment-7964777253) exposed a blind spot in our checker. The kernel reached `READY`, but the checker expected 4 KiB pages everywhere. The inherited stack can also use 2 MiB pages. [#145](https://github.com/bit-foundry-labs/embers-kernel/pull/145) added coverage for that case while keeping the 4 KiB requirement for ELF segments and the dedicated test stack.

The [December 26 run on main](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52064384538) booted each combination twice on both `max` and `qemu64`, using the default and `transition-stack-smoke` builds. Each page size describes the mapping at one sampled address just below the early stack pointer.

| QEMU firmware | Boots passed | Page size observed at `RSP - 8` |
| --- | ---: | ---: |
| BIOS | 8 of 8 | 4 KiB |
| UEFI via OVMF | 8 of 8 | 2 MiB |

These are emulator observations. The full exception suite under UEFI, Secure Boot and physical hardware remain unverified.

| Area | Evidence on `main` | Open question |
| --- | --- | --- |
| Boot stack | [#133](https://github.com/bit-foundry-labs/embers-kernel/pull/133), [#134](https://github.com/bit-foundry-labs/embers-kernel/pull/134) and [#139](https://github.com/bit-foundry-labs/embers-kernel/pull/139) compare entry RSP with the CPU trace and check the minimum 64 KiB window against the boot memory map. [#149](https://github.com/bit-foundry-labs/embers-kernel/pull/149) adds a feature-only pre-move `KernelState` extent/RSP probe; [post-merge CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52564130052) passed on `83aa4be7`. | When does the last dependency on the old stack end? The probe can affect stack layout and does not bound peak use. |
| Exception handling | [#138](https://github.com/bit-foundry-labs/embers-kernel/pull/138) checks the double-fault route to IST1. [#140](https://github.com/bit-foundry-labs/embers-kernel/pull/140) tests the descriptor guard. [#141](https://github.com/bit-foundry-labs/embers-kernel/pull/141) clears inherited FS and GS selectors when installing the GDT. | Would every required descriptor, handler and stack survive a page-table switch? |
| Capture integrity | [#147](https://github.com/bit-foundry-labs/embers-kernel/pull/147) tests all 512 identity bits on the host. Each live boot rejected 24 identity changes and three incorrect final frames. | How can the serial log be tied to the same boot as the CPU snapshot? |

### Latest M06 review evidence (December 29)

These are open PRs, not changes already on `main`. The kernel still uses Limine's page tables. Crichalchemist's independent reviews added targeted validation and reproduction evidence; the table distinguishes the revisions evaluated from ongoing CI.

| Review candidate and exact revision | Evidence | Remaining question |
| --- | --- | --- |
| [#155](https://github.com/bit-foundry-labs/embers-kernel/pull/155) ([`8a8dfbff`](https://github.com/bit-foundry-labs/embers-kernel/commit/8a8dfbff21fa5c37622e82aa74002c77439c1477)) | Casals moved the copied boot map and installed kernel state into static storage. 5/5 workflows passed; [boot CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52612312005) reports a 1,152-byte post-init stack sample and a 552-byte installed `KernelState` inside the kernel's writable LOAD segment across BIOS/OVMF and both CPU profiles. | Required `SAFETY:` comments remain outstanding; the optional regression patch was rehearsed in isolation, not pushed to the contributor branch. Segment containment alone does not establish exact object identity or complete stack lifetime. |
| [#152](https://github.com/bit-foundry-labs/embers-kernel/pull/152) ([`7652a2a3`](https://github.com/bit-foundry-labs/embers-kernel/commit/7652a2a39e5de5fba7b68be54c7ecf93b235fcc8)) | [Memory CI at `07ceb65a`](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52664963726) confirmed 32 rejected census mutations, two positive controls, 408 concrete constructor cases and ten persistent registered pages. [Kani at `e18ada19`](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52665818151) passed the restored minimum-capacity proof. | Eight-frame proofs and duplicate-slot negative control still encountered runner shutdowns. A bounded direct registry scan replaces nested iterator adapters in the new revision; fresh CI must confirm equivalent behavior and verification. No complete formal or physical ownership claim. |
| [#150](https://github.com/bit-foundry-labs/embers-kernel/pull/150) ([`af5d73a1`](https://github.com/bit-foundry-labs/embers-kernel/commit/af5d73a18ac23c3ea4c3b292a0141d2fdce94b02)) | The independently reviewed prior revision `51abbffb` passed all five workflows. Reconciled with current main without changing any existing main file; [new DARH CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52670242795) passed host tests, release evidence and four live capture lanes. | Other standard workflows require exact-head confirmation. Capture and mapping evidence still precedes #155 and must be refreshed if that change is integrated. |
| [#151](https://github.com/bit-foundry-labs/embers-kernel/pull/151) ([`a4cc02a1`](https://github.com/bit-foundry-labs/embers-kernel/commit/a4cc02a16a35e12eb28d8bdeb5b0451bef2257eb)) | The independently reviewed prior revision `214cfb0a` passed all five workflows. The stacked branch now includes the reconciled #150; [new DARH CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52670245747) passed the host suite (live capture/release lanes intentionally skipped). | Other standard workflows require exact-head confirmation. Historical replay and synthetic controls are not new live ownership evidence. Bind the raw map, mappings and #152 census in a single launch. |

#### A promising reduction in boot stack usage

In #155, Casals identified by-value copies of a 3 KiB memory-map array as a likely contributor to the oversized inherited-stack path. His GDB/QEMU BIOS/max measurements report:

| Build | Before | After |
| --- | ---: | ---: |
| Default | 13,088 bytes | 1,336 bytes |
| Transition stack smoke | 19,824 bytes | 1,352 bytes |

[Independent review by crichalchemist](https://github.com/bit-foundry-labs/embers-kernel/pull/155#issuecomment-8205457438) reproduced these BIOS QEMU TCG high-water observations below entry RSP. The 1,152-byte CI observation is a separate post-init point sample, not peak usage. Neither establishes a complete stack bound or authorizes a transition.

In #152, the former high-address test mismatch was corrected to reflect the allocator's checked-arithmetic error precedence; all 408 concrete cases now pass on the actual Rust constructor. The live guest census tracks both boot and smoke backing ranges, but does not retain the temporary ledger's per-slot ownership after it drops. Remaining Kani proofs are still needed for the proposed bounded formal evidence. The eight-frame runner interruptions have not produced a constructor counterexample. Restoring the minimum-capacity unwind bound made that bounded proof pass; the new direct registry traversal targets solver complexity without changing the intended visit order, checked arithmetic or transaction order. Its correctness and proof performance still require CI. The error-precedence policy is tracked separately in [#158](https://github.com/bit-foundry-labs/embers-kernel/issues/158).

**Next on the critical path:**

1. Complete the static placement safety review and validate the additional regression tests.
2. Cross-check live registry backing against the same boot's raw map and mappings; complete the remaining bounded proof work.
3. Establish live-object and exception-state survival under a candidate page-table root, without activating it.
4. Obtain separate approval before any privileged transition or reclamation.

Section D of [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) remains blocked. No live page-table writes, CR3 changes, stack switches, reclamation or physical hardware tests are authorized.

### Research you can run on a host

| Area | What the tests cover | Limits |
| --- | --- | --- |
| Frame accounting and lifetime | Bounded allocation checks ([#105](https://github.com/bit-foundry-labs/embers-kernel/pull/105), [#123](https://github.com/bit-foundry-labs/embers-kernel/pull/123)), concurrent boot permit tests ([#124](https://github.com/bit-foundry-labs/embers-kernel/pull/124)) and stale acknowledgments ([#122](https://github.com/bit-foundry-labs/embers-kernel/pull/122)) | Selected schedules and finite models cannot establish safe physical reuse. |
| Paging | Staged failures ([#102](https://github.com/bit-foundry-labs/embers-kernel/pull/102)), frame collisions ([#108](https://github.com/bit-foundry-labs/embers-kernel/pull/108)), synthetic two-root checks ([#125](https://github.com/bit-foundry-labs/embers-kernel/pull/125), [#126](https://github.com/bit-foundry-labs/embers-kernel/pull/126)) and an ELF parser ([#118](https://github.com/bit-foundry-labs/embers-kernel/pull/118)) | The replacement root is still synthetic. |
| Delegation and revocation | [#146](https://github.com/bit-foundry-labs/embers-kernel/pull/146) tests charges that invalidate old budget observations and retirement after slot reuse. [#143](https://github.com/bit-foundry-labs/embers-kernel/pull/143) models when two memory regions can be released independently. | These models assume specific ordering and ownership rules. The kernel does not yet enforce capabilities. |
| Scheduling | [#130](https://github.com/bit-foundry-labs/embers-kernel/pull/130) compares 18,954 completion cases and 46,656 budgeted dispatch runs against reference results. | The dispatch comparison fully funds every job. Partial funding and forced fallback remain outside that comparison. |

**Still ahead** are kernel-owned page tables, user-mode isolation, system calls, IPC, runtime capability enforcement, multitasking and safe reclamation of memory used by devices. The frame ledger’s symbolic owner IDs cannot authenticate a process.

## Boot Embers in headless QEMU

**Development emulator only. Do not boot on physical hardware.** On Ubuntu or WSL2 Ubuntu, install Git and [rustup](https://rustup.rs) first.

```bash
git clone https://github.com/bit-foundry-labs/embers-kernel.git
cd embers-kernel
sudo apt-get update
sudo apt-get install -y make binutils gcc libc6-dev python3 qemu-system-x86 xorriso curl tar
cd rust-kernel
rustup toolchain install 1.90.0 --component clippy,rustfmt --target x86_64-unknown-none
cd ..
make rust-check
make rust-iso
qemu-system-x86_64 -cpu max -m 256M -cdrom build/embers-rust.iso \
  -display none -serial stdio -monitor none -no-reboot
```

The serial log should contain `READY: Embers Rust no_std entry reached.`. The kernel halts intentionally. Press Ctrl+C to stop QEMU. The measured emulator baseline is documented in [the Rust boot notes](rust-kernel/README.md): `-cpu max` is retained as a control profile and `qemu64` is the current minimum **tested emulator** model. This is not a minimum hardware requirement.

These Rust memory and ownership tests run without QEMU.

```bash
make rust-memory-test
make rust-ledger-test
```

For the exception smoke tests, see [M03 exception instructions](rust-kernel/M03_EXCEPTIONS.md); for allocation and ownership semantics see [M04](rust-kernel/M04_PHYSICAL_MEMORY.md) and [M05](rust-kernel/M05_FRAME_LEDGER.md). The [CI workflows](.github/workflows/) run these against supported development-emulator configurations.

A contributor-provided Ubuntu 24.04 Dockerfile was merged in [#156](https://github.com/bit-foundry-labs/embers-kernel/pull/156) as an alternative development setup. The contributor tested the image; an independent image build has not yet been verified.

The earlier C prototype remains accessible as [historical PR #2](https://github.com/bit-foundry-labs/embers-kernel/pull/2). It is **not** required to build or execute the Rust kernel.

To run the host research tests from the repository root, use a Rust toolchain with Cargo installed.

```bash
cargo test --offline --manifest-path experiments/rust-policy-guard/Cargo.toml
cargo test --offline --manifest-path experiments/scheduler-baseline/Cargo.toml --test dispatch_oracle
```

## Learn by contributing

**First task · Trace one boot step in your browser.** Open [main.rs](rust-kernel/src/main.rs), find `kernel_entry`, then find `check_boot_memory` in the same file. Follow its call to `initial_frame_pool` in [boot_memory.rs](rust-kernel/src/boot_memory.rs). Where does Embers copy a Limine memory-map entry into a Rust value? Link the line and explain which values Embers can read later without following the bootloader’s pointer again.

Share your answer on [#89](https://github.com/bit-foundry-labs/embers-kernel/issues/89). `archweave` volunteered to lead the boot map, so coordinate there before starting a separate document. The [Learning Lab](docs/learning/README.md) has more exercises on memory ownership and unsafe Rust.

Prefer to run the code? Follow the [QEMU instructions](#boot-embers-in-headless-qemu) and compare your serial output with the [completed Ubuntu reproduction](rust-kernel/README.md#ubuntu-2604-reproduction-record-issue-8). Use an emulator only.

## Help build it

A short review on the relevant issue or PR is enough to get started. For substantial work, check the [open PRs](https://github.com/bit-foundry-labs/embers-kernel/pulls) and comment on the issue first so others know what you’re investigating.

- **What did you check?** Link the commit and the specific lines, test or paper you used.
- **What did you find?** State your expectation and what you observed. For a test, include the command, configuration and a short output excerpt.
- **What remains uncertain?** Name one untested assumption or a case that could change your conclusion.

For a patch, follow the [contribution guide](CONTRIBUTING.md) and [test selection guide](CONTRIBUTING.md#run-the-right-checks-before-opening-a-pr). See the [review standard](docs/CODE_REVIEW_STANDARD.md) and [Code of Conduct](CODE_OF_CONDUCT.md). For a suspected vulnerability, follow the [security policy](SECURITY.md) before sharing details publicly.

## Reviewers and future maintainers

Start with a [review question](#independent-reviewers-wanted) or the [capability threat model (#12)](https://github.com/bit-foundry-labs/embers-kernel/issues/12). You can ask for a first review assignment or link examples of your work in the [role-interest form](https://github.com/bit-foundry-labs/embers-kernel/issues/new?template=role_interest.md) when expressing interest in community review.

Recognition requires your consent and a recorded maintainer decision. It grants no automatic GitHub permissions. Maintainers are invited separately based on sustained work and trust, with defined responsibilities and limited access. See [community roles](docs/CONTRIBUTOR_ROLES.md) for the selection process.

## License and stewardship

An experimental open-source project stewarded by [Bit Foundry Labs](https://github.com/bit-foundry-labs), licensed under [Apache-2.0](LICENSE). See [governance](docs/GOVERNANCE.md) and [security policy](SECURITY.md). Contributions are welcome; participation does not imply funding, employment, or publication credit.
