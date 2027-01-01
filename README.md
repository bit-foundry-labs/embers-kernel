# Embers Kernel

**An open-source, Rust-first microkernel research project for AI-oriented operating systems.**

Embers boots a freestanding Rust `no_std` kernel on x86-64 in QEMU. It handles early CPU exceptions and tracks physical frames. **The next milestone is taking ownership of paging.** Today, the kernel still runs on the stack and page tables supplied by Limine, the bootloader.

We're investigating what the kernel should control when applications and AI agents compete for CPU time, memory, and eventually accelerator resources. The aim is a small, predictable enforcement layer: capability-based authority, explicit resource budgets, isolation, and measurable performance.

**This is a research effort, not a working general-purpose operating system or a benchmark-proven AI-optimized kernel.**

[Research Atlas](docs/research/ARCHITECTURE_MATRIX.md) · [Obsidian research bridge](docs/research/OBSIDIAN_BRIDGE.md) · [Start learning](docs/learning/README.md) · [Validation Lab](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site) · [Contribute](CONTRIBUTING.md) · [Research roadmap](docs/CONTRIBUTOR_ROADMAP.md) · [Open issues](https://github.com/bit-foundry-labs/embers-kernel/issues) · [Contributor launch milestone](https://github.com/bit-foundry-labs/embers-kernel/issues/24)

## Help Embers take over paging

[Milestone 06 (M06)](https://github.com/bit-foundry-labs/embers-kernel/issues/110) is our project’s name for moving from Limine’s page tables to our own. Which parts of memory must stay accessible during the switch? How can we tell that every observation came from the same boot?

**Pick one question to investigate.** Each issue includes a host test you can run without booting QEMU. A reproducible finding is welcome even if you don’t submit code.

| If you enjoy… | Start here | First experiment |
| --- | --- | --- |
| Python and test fixtures | [#167 · Check QEMU memory reads](https://github.com/bit-foundry-labs/embers-kernel/issues/167) | Change one recorded address by 4 KiB. Can the checker tell that the saved bytes came from a different page? |
| Rust and memory layout | [#168 · Map live kernel objects](https://github.com/bit-foundry-labs/embers-kernel/issues/168) | Show how a 16 KiB stack can span five 4 KiB pages. Which objects share its boundary pages? |
| x86-64 paging | [#169 · Check page permissions](https://github.com/bit-foundry-labs/embers-kernel/issues/169) | Map one physical frame at two virtual addresses. Can one mapping write to code that the other can execute? |
| Assembly and calling conventions | [#170 · Trace boot stack use](https://github.com/bit-foundry-labs/embers-kernel/issues/170) | Annotate the first instructions of one kernel build. How much stack use can you infer from the saved stack pointer? |

Comment on the issue with the case you’re taking. [Share your findings](#help-build-it) there or link a focused PR. New to kernels? Start with the [boot-path walkthrough](https://github.com/bit-foundry-labs/embers-kernel/issues/89).

**Waiting on evidence.** [Frame ownership reconciliation](https://github.com/bit-foundry-labs/embers-kernel/issues/171) and [offline replacement page tables](https://github.com/bit-foundry-labs/embers-kernel/issues/172) are open for design feedback. Their issue descriptions list the prerequisites for implementation.

## Independent reviewers wanted

**[Help wanted: independent specialist review (#164)](https://github.com/bit-foundry-labs/embers-kernel/issues/164).** Pick a bounded model, an ABI/stack assumption, or a capture/paging evidence check. Partial reviews with reproducible findings are welcome.

[Review gate #110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) · [Run the kernel](#boot-embers-in-headless-qemu) · [Start with a host test](#try-a-test-without-booting-qemu) · [Open PRs](https://github.com/bit-foundry-labs/embers-kernel/pulls)

### Pick a current review task (December 30, 2026)

| If you know… | Review target | What would help |
| --- | --- | --- |
| Rust or x86-64 stack layout | [Merged #155](https://github.com/bit-foundry-labs/embers-kernel/pull/155), [#161](https://github.com/bit-foundry-labs/embers-kernel/pull/161) | Reproduce exact-binary stack use after static initialization, including UEFI and exception paths; establish backing and last use. |
| Rust allocators or formal verification | [Merged #162](https://github.com/bit-foundry-labs/embers-kernel/pull/162), [#164](https://github.com/bit-foundry-labs/embers-kernel/issues/164) | Challenge error precedence, failure atomicity and bounded-model correspondence. #152/#162 constructor proofs and negative controls have passed at their PR heads. |
| QEMU, paging or adversarial tests | [DARH research](research/darh/README.md), [#164](https://github.com/bit-foundry-labs/embers-kernel/issues/164), [contributor draft #163](https://github.com/bit-foundry-labs/embers-kernel/pull/163) | Audit evidence capture and bind the raw map, initial claims, temporary ledger, retained registry and protected-role inventory to one independently established launch identity. |
| OS architecture | [#110, Section D](https://github.com/bit-foundry-labs/embers-kernel/issues/110#d-hardware-writing-gate-blockers-remain-until-demonstrated-reviewed-and-approved), [paging contract](docs/PAGING_TRANSITION_V1.md) | Pick one live object (code, stack, allocator or exception state) and identify what must remain mapped under both roots. |

#149, #155, #161, #152 and #162 are merged; #160 was superseded with unique coverage preserved and #158 is closed. #150 and #151 are now integrated as host research, not privileged implementation. Contributor draft #163 extends the same-launch comparison with synthetic tests; CI integration and review remain pending. Merged [#165](https://github.com/bit-foundry-labs/embers-kernel/pull/165) complements it with a [host-only QMP lifecycle rehearsal](research/darh/M06_QMP_CONTINUITY.md) for reset and continuity failures that a VM UUID alone cannot distinguish. Live acquisition is not yet integrated. Independent specialist review is tracked in [#164](https://github.com/bit-foundry-labs/embers-kernel/issues/164), and [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) remains the open safety gate.

A useful first contribution can be a small source review, a reproducible test or a correction to an assumption. Share the result on the relevant PR or [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110). Use QEMU, not physical hardware. No privileged page-table writes, CR3 changes, stack switches or frame reclamation are authorized.

### Try a test without booting QEMU

With Make and Python 3.10 or newer installed, run this from the repository root.

```bash
make rust-active-pte-test
```

Look for `PASS` and `no live QEMU`. In [`self_test`](scripts/check_active_pte_qmp.py), find the `huge` fixture. Why does the inherited stack check accept a 2 MiB page while the ELF check rejects the same mapping? Compare the calls to `walk_4k_only` and look for `allow_stack_2m`.

## Effective and efficient testing

Embers values evidence, not test volume. Every test should answer a specific engineering question, protect an invariant, or reproduce a known regression. Conserve contributor time, compute resources and CI capacity without compromising correctness.

- **Choose the smallest useful check.** Start with the relevant host fixture or unit test. Use QEMU when the change affects boot, hardware-facing behavior, permissions, isolation or other emulator-observable invariants. Follow the [test selection guide](CONTRIBUTING.md#run-the-right-checks-before-opening-a-pr).
- **Reuse verified evidence.** Check existing results for the exact revision, configuration and inputs before repeating a test. Rerun when those inputs change, a result is suspect, or an independent reproduction adds evidence. Retry failed jobs rather than successful jobs when appropriate.
- **Avoid duplicate work.** Review open PRs and existing coverage before adding tests or commits. Prefer a focused negative control for a demonstrated gap over another broad test suite. Group related changes into one reviewable increment rather than repeatedly triggering CI.
- **Preserve required verification.** All checks required by [branch protection](docs/BRANCH_PROTECTION.md) must still run and pass. Security-sensitive changes and milestone integration require comprehensive applicable regression evidence; do not skip, weaken or disguise a required test to save time or Actions usage.
- **Prioritize review and integration.** When tests already answer the question, move to the next outstanding review, integration decision or engineering dependency. Report the revision, relevant outcomes and limitations instead of treating green CI or a high test count as a security guarantee.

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
| M06 in progress | Read-only inherited mapping checks, static boot map and kernel state, transactional smoke backing, bounded host proofs | [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) tracks the conditions for replacing the page tables. |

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
| Boot stack | [#139](https://github.com/bit-foundry-labs/embers-kernel/pull/139) compares entry RSP and the minimum 64 KiB inherited window; [#155](https://github.com/bit-foundry-labs/embers-kernel/pull/155) installs the copied map and kernel state in static storage, with [#161](https://github.com/bit-foundry-labs/embers-kernel/pull/161) adding boundary fixtures. | Establish exact object backing, peak stack footprint, and last use of the inherited stack. |
| Exception handling | [#138](https://github.com/bit-foundry-labs/embers-kernel/pull/138) checks the double-fault route to IST1. [#140](https://github.com/bit-foundry-labs/embers-kernel/pull/140) tests the descriptor guard. [#141](https://github.com/bit-foundry-labs/embers-kernel/pull/141) clears inherited FS and GS selectors when installing the GDT. | Would every required descriptor, handler and stack survive a page-table switch? |
| Capture integrity | [#147](https://github.com/bit-foundry-labs/embers-kernel/pull/147) tests all 512 identity bits on the host. Each live boot rejected 24 identity changes and three incorrect final frames. | How can the serial log be tied to the same boot as the CPU snapshot? |

### Latest M06 review evidence (December 30)

The kernel still uses Limine's page tables. These merged changes and open research proposals are distinct evidence layers. Copilot's reviews of #150/#151 supported research-only integration; independent human review remains outstanding. Crichalchemist's independent reviews added targeted validation and reproduction evidence; CI success is not formal approval or a hardware proof.

| Review candidate and exact revision | Evidence | Remaining question |
| --- | --- | --- |
| [#155](https://github.com/bit-foundry-labs/embers-kernel/pull/155), [#161](https://github.com/bit-foundry-labs/embers-kernel/pull/161) (merged) | Static map/state placement, safety comments, compiler-enforced `Send` bound and one-shot installation; [final #155 boot CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52708520472) and [#161](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52778996885) passed on both CPU profiles. | Independent exact-binary measurement of the merged head across firmware and exception paths; segment containment does not prove object identity or lifetime. |
| [#152](https://github.com/bit-foundry-labs/embers-kernel/pull/152) (merged at [`b7c65b8c`](https://github.com/bit-foundry-labs/embers-kernel/commit/b7c65b8c659604c442260c76fb48a904a930dbf6)) | All five exact-head workflows passed: [memory](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52783299192) includes 408 concrete cases, 32 rejected reports and two positive controls; [Kani](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52783298922) passed all eight constructor harnesses, the registry/allocator proofs and mutation controls. | The live guest census establishes numeric backing, not complete physical ownership or per-slot state after drop. |
| [#150](https://github.com/bit-foundry-labs/embers-kernel/pull/150) (merged at [`99d0883d`](https://github.com/bit-foundry-labs/embers-kernel/commit/99d0883d5ad9873817b95b3f24f6f8fda7f155af)) | [DARH exact-head CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52793490715) passed all seven jobs, including two release-evidence builds and four capture lanes; all five PR workflows passed. Copilot's two code findings were addressed with regression controls. | Independent review of bounded-model correspondence and ABI/stack assumptions against retained evidence ([#164](https://github.com/bit-foundry-labs/embers-kernel/issues/164)); no ownership or candidate-root proof. |
| [#151](https://github.com/bit-foundry-labs/embers-kernel/pull/151) (merged at [`7cc77a36`](https://github.com/bit-foundry-labs/embers-kernel/commit/7cc77a36cf3ed1b9f17902c6cb3a69b8590f1f88)) | Both sets of five exact-head workflows passed, including [synthetic raw-map oracle CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52811503021); Copilot recommended approval. | Independent review and historical archive replay of the revised tool remain outstanding; numeric consistency is not physical ownership. |
| [#162](https://github.com/bit-foundry-labs/embers-kernel/pull/162) (merged at [`798ba410`](https://github.com/bit-foundry-labs/embers-kernel/commit/798ba41091e719ce37083baf169d9b286b43538d)) | All five exact-head workflows passed, including [memory](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52785083235) and [Kani](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52785083193) low/high classification and rollback proofs. | Independent review of error precedence remains welcome; no change in allocation admission or authority. |
| [#163](https://github.com/bit-foundry-labs/embers-kernel/pull/163) (open contributor draft) | Retirednewbie's same-launch synthetic model reproduced locally against reconciled #151: 31 foreign-VM and 31 later-boot substitutions rejected; two matched fixtures account for 2 + 8 + 22 = 32 pages. | Integrate tests into CI, reconcile the branch and review. Synthetic identities are not authenticated live capture or an owner ledger. |
| [#165](https://github.com/bit-foundry-labs/embers-kernel/pull/165) (merged at [`fe3ad7cb`](https://github.com/bit-foundry-labs/embers-kernel/commit/fe3ad7cba3485aeed8039d45abe7189d7b2c065f)) | All five exact-head workflows at `03593c3f` passed, including [DARH host CI](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/52821797205): mocked QMP rehearsal (two positive, 27 negative controls in normal and optimized Python), legacy framing and active-PTE checks. Three deliberate defects were detected locally. | Copilot recommended approval; independent human review, actual QMP transport, event completeness, live acquisition integration and ownership remain unverified. |

#### A promising reduction in boot stack usage

In #155, Casals identified by-value copies of a 3 KiB memory-map array as a likely contributor to the oversized inherited-stack path. His GDB/QEMU BIOS/max measurements report:

| Build | Before | After |
| --- | ---: | ---: |
| Default | 13,088 bytes | 1,336 bytes |
| Transition stack smoke | 19,824 bytes | 1,352 bytes |

[Independent review by crichalchemist](https://github.com/bit-foundry-labs/embers-kernel/pull/155#issuecomment-8205457438) reproduced these BIOS QEMU TCG high-water observations below entry RSP on the earlier `8a8dfbff` revision; independent reproduction on the merged revision remains outstanding. The 1,152-byte CI observation is a separate post-init point sample, not peak usage. Neither establishes a complete stack bound or authorizes a transition.

In #152, the indexed registry scan preserved intended validation order and enabled the bounded constructor proofs to finish. The live BIOS/max guest census records ten persistent numeric pages (two boot and eight smoke backing); it does not retain temporary per-slot ownership after ledger drop. [#158](https://github.com/bit-foundry-labs/embers-kernel/issues/158) is closed by merged #162: representable over-capacity requests report exhaustion before address addition; unrepresentable byte counts still report arithmetic overflow.

**Next on the critical path:**

1. Independently review the merged DARH models, ABI/stack assumptions and evidence ([#164](https://github.com/bit-foundry-labs/embers-kernel/issues/164)); reproduce static placement and stack high-water at the merged revision.
2. Review and integrate #163's synthetic same-launch tests; use merged #165's mocked lifecycle rehearsal as a baseline to establish trusted-host launch identity and continuity before reconciling live registry backing with the same boot's raw map and protected inventory. Reject mixed, wrong-launch and missing reports; count the eight temporary slots only inside their backing.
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
