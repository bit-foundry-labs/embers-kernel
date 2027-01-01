# Embers Kernel

**An open-source, Rust-first microkernel research project for AI-oriented operating systems.**

Embers boots a freestanding Rust `no_std` kernel on x86-64 in QEMU. It handles early CPU exceptions and tracks physical frames. **The next milestone is taking ownership of paging.** Today, the kernel still runs on the stack and page tables supplied by Limine, the bootloader.

We're investigating what the kernel should control when applications and AI agents compete for CPU time, memory, and eventually accelerator resources. The aim is a small, predictable enforcement layer: capability-based authority, explicit resource budgets, isolation, and measurable performance.

**This is a research effort, not a working general-purpose operating system or a benchmark-proven AI-optimized kernel.**

[Research Atlas](docs/research/ARCHITECTURE_MATRIX.md) · [Obsidian research bridge](docs/research/OBSIDIAN_BRIDGE.md) · [Start learning](docs/learning/README.md) · [Validation Lab](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site) · [Contribute](CONTRIBUTING.md) · [Research roadmap](docs/CONTRIBUTOR_ROADMAP.md) · [Open issues](https://github.com/bit-foundry-labs/embers-kernel/issues) · [Contributor launch milestone (completed)](https://github.com/bit-foundry-labs/embers-kernel/issues/24)

## Help Embers take over paging

[Milestone 06 (M06)](https://github.com/bit-foundry-labs/embers-kernel/issues/110) is our project’s name for moving from Limine’s page tables to our own. Which parts of memory must stay accessible during the switch? How can we tell that every observation came from the same boot?

**Start with a review or a reproducible experiment.** Each of the four tasks has an open draft implementation. Review the existing work before writing another checker. A finding, counterexample or independent reproduction is welcome without a code contribution.

| If you enjoy… | Issue / draft PR | First experiment |
| --- | --- | --- |
| Python and test fixtures | [#167](https://github.com/bit-foundry-labs/embers-kernel/issues/167) / [#174](https://github.com/bit-foundry-labs/embers-kernel/pull/174) | Change one recorded address by 4 KiB. Can the checker detect that the saved bytes came from a different page? |
| Rust and memory layout | [#168](https://github.com/bit-foundry-labs/embers-kernel/issues/168) / [#175](https://github.com/bit-foundry-labs/embers-kernel/pull/175) | Show how a 16 KiB stack can span five 4 KiB pages when unaligned. Which objects share boundary pages? |
| x86-64 paging | [#169](https://github.com/bit-foundry-labs/embers-kernel/issues/169) / [#176](https://github.com/bit-foundry-labs/embers-kernel/pull/176) | In an offline mapping fixture, test whether one physical frame can have distinct writable and executable aliases. |
| Assembly and calling conventions | [#170](https://github.com/bit-foundry-labs/embers-kernel/issues/170) / [#177](https://github.com/bit-foundry-labs/embers-kernel/pull/177) | Annotate one exact kernel build; distinguish a point-in-time stack sample from peak usage and check exception-stack coverage. |

Comment on the issue with the case you're taking and [share your findings](#help-build-it). New to kernels? Start with the [boot-path walkthrough](https://github.com/bit-foundry-labs/embers-kernel/issues/89).

**Waiting on evidence:** [Frame ownership reconciliation](https://github.com/bit-foundry-labs/embers-kernel/issues/171) and [offline replacement page tables](https://github.com/bit-foundry-labs/embers-kernel/issues/172) remain open for design feedback. Their issue descriptions list the prerequisites for implementation.

## Independent reviewers wanted

**[Help wanted: independent specialist review (#164)](https://github.com/bit-foundry-labs/embers-kernel/issues/164).** Pick a bounded model, an ABI/stack assumption, or an evidence check. Partial reviews with reproducible findings are welcome.

[Review gate #110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) · [Run the kernel](#boot-embers-in-headless-qemu) · [Start with a host test](#try-a-test-without-booting-qemu) · [Open PRs](https://github.com/bit-foundry-labs/embers-kernel/pulls)

### Pick a current review task (January 1, 2027)

All five drafts below had seven successful check jobs and two intentionally skipped release-evidence/live-capture jobs at the recorded heads. They remain unmerged; passing checks do not establish hardware safety or independent approval. Follow each PR for updates.

| Draft / checked head | Review focus |
| --- | --- |
| [#163](https://github.com/bit-foundry-labs/embers-kernel/pull/163) · `ccf95cb4` | Contributor same-launch synthetic ownership model: reject mixed observations, reconcile the branch (still based on the earlier research branch) and integrate the tests appropriately. |
| [#174](https://github.com/bit-foundry-labs/embers-kernel/pull/174) · `6825518d` | Match recorded offline QMP physical reads to archived bytes, including contradictory or missing records. Offline consistency is not live authentication. |
| [#175](https://github.com/bit-foundry-labs/embers-kernel/pull/175) · `d1e71a1c` | Independently derive ELF live-object coverage; challenge mapping and object-role completeness. |
| [#176](https://github.com/bit-foundry-labs/embers-kernel/pull/176) · `91dd2a27` | Check physical writable/executable overlap, effective ancestor permissions and alias witnesses. Archived findings are not a security guarantee. |
| [#177](https://github.com/bit-foundry-labs/embers-kernel/pull/177) · `47193bf3` | Reconstruct the exact archived boot stack and exception-storage coverage; distinguish inferred bounds from live high-water measurements. |

The merged [DARH research](research/darh/README.md), [#150](https://github.com/bit-foundry-labs/embers-kernel/pull/150), [#151](https://github.com/bit-foundry-labs/embers-kernel/pull/151), [#152](https://github.com/bit-foundry-labs/embers-kernel/pull/152), [#155](https://github.com/bit-foundry-labs/embers-kernel/pull/155), [#161](https://github.com/bit-foundry-labs/embers-kernel/pull/161), [#162](https://github.com/bit-foundry-labs/embers-kernel/pull/162) and [#165](https://github.com/bit-foundry-labs/embers-kernel/pull/165) also need independent review of model correspondence, failure atomicity, ABI assumptions and evidence limitations. The [December evidence checkpoint](docs/research/M06_EVIDENCE_2026-12-30.md) records their exact verification history.

Use QEMU or host-only fixtures, not physical hardware. No privileged page-table writes, CR3 changes, stack switches or frame reclamation are authorized. See the [paging contract](docs/PAGING_TRANSITION_V1.md) and [#110 Section D](https://github.com/bit-foundry-labs/embers-kernel/issues/110#d-hardware-writing-gate-blockers-remain-until-demonstrated-reviewed-and-approved).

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

The December work improved inherited-mapping checks, static boot-state placement, allocator verification and capture integrity. A contributor's UEFI reproduction exposed the need to handle inherited 2 MiB stack mappings while retaining the 4 KiB ELF requirement. The December 26 main run recorded 16 successful BIOS/OVMF QEMU boots across two CPU profiles and two build variants; it was not physical-hardware or full UEFI exception validation.

### December 30 M06 evidence (historical)

The [December evidence checkpoint](docs/research/M06_EVIDENCE_2026-12-30.md) preserves the exact commits, CI links, BIOS/UEFI observations, bounded proofs, negative controls and open questions, including the historical stack measurements.

#### A promising reduction in boot stack usage

The earlier BIOS QEMU TCG measurements on #155 independently reproduced a reduction from 13,088 to 1,336 bytes in the default build and from 19,824 to 1,352 bytes in the transition-stack smoke build. These are historical high-water observations, not a complete stack bound. See the [measurement record](docs/research/M06_EVIDENCE_2026-12-30.md#a-promising-reduction-in-boot-stack-usage) for the exact revision and limitations.

**Next on the critical path:** review the five open drafts and reconcile the contributor branch; establish trustworthy same-launch evidence; reconcile frame ownership (#171); and evaluate private replacement page tables offline (#172). Do not treat host tests or archived observations as approval to switch paging roots.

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
