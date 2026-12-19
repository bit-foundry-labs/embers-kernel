# Embers Kernel

**An open-source, Rust-first microkernel research project for AI-oriented operating systems.**

We're investigating what the kernel should control when applications and AI agents compete for CPU time, memory, and eventually accelerator resources. The aim is a small, predictable enforcement layer: capability-based authority, explicit resource budgets, isolation, and measurable performance.

[Start learning](docs/learning/README.md) · [Validation Lab](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site) · [Contribute](CONTRIBUTING.md) · [Research roadmap](docs/CONTRIBUTOR_ROADMAP.md) · [Open issues](https://github.com/bit-foundry-labs/embers-kernel/issues) · [Contributor launch milestone](https://github.com/bit-foundry-labs/embers-kernel/issues/24)

## Independent reviewers wanted

**When can Embers safely stop using the stack Limine gave it?** In [four QEMU boots](https://github.com/bit-foundry-labs/embers-kernel/actions/runs/50413980744), our opt-in test found all 16 pages of the minimum 64 KiB stack window outside the initial allocator pool. We still need to identify the last code that can use those pages. If a function still holds a reference into the old stack, reusing that memory could overwrite data it needs.

**[Review the stack handoff question in #110](https://github.com/bit-foundry-labs/embers-kernel/issues/110)** · [Try a first contribution](#learn-by-contributing) · [Browse open PRs](https://github.com/bit-foundry-labs/embers-kernel/pulls)

These changes have merged. We still need independent review, especially of the entry assembly and the assumptions behind the tests. You can review the source in a browser without repository write access.

| If you know… | Start here | What would help |
| --- | --- | --- |
| Rust and memory ownership | [Stack lifetime model (#132)](https://github.com/bit-foundry-labs/embers-kernel/pull/132) and [kernel state](rust-kernel/src/kernel_state.rs) | Trace one value that survives boot initialization. Does it own its data or retain a reference to the old stack? Link the source that supports your answer. |
| x86-64 calling conventions | [Entry capture (#133)](https://github.com/bit-foundry-labs/embers-kernel/pull/133) and [entry code](rust-kernel/src/main.rs) | Check the register handoff, stack alignment and eight-byte return slot against the [Limine protocol](https://github.com/limine-bootloader/limine-protocol/blob/trunk/PROTOCOL.md). |
| Allocators and testing | [Frame checks (#134)](https://github.com/bit-foundry-labs/embers-kernel/pull/134) and [memory tests](rust-kernel/src/memory.rs) | Check whether a partial edge page, a gap or an overlapping descriptor could pass. Identify the test that catches it or propose a missing case. |
| Exception handling | [Descriptor setup (#80)](https://github.com/bit-foundry-labs/embers-kernel/pull/80) and [unsafe boundaries](rust-kernel/UNSAFE_BOUNDARIES.md) | Review the implicit memory accesses during segment loads and explain what the observed task register selector leaves unknown. |

For a focused review, [share your evidence](#help-build-it) on #110. Under the [paging contract](docs/PAGING_TRANSITION_V1.md), we keep page-table writes, CR3 replacement, stack switching and frame reclamation blocked.

## Research challenges

Pick one question and share a result someone else can reproduce. The time estimates cover a first pass.

| Challenge | Starting point and reading | First contribution |
| --- | --- | --- |
| Follow the boot sequence (beginner, 1–2 hours) | [#89](https://github.com/bit-foundry-labs/embers-kernel/issues/89) and [Rust boot notes](rust-kernel/README.md) | Check one step in the [boot trace](#learn-by-contributing) and flag a missing link or assumption. |
| Test capability revocation (intermediate, 2–4 hours) | [#14](https://github.com/bit-foundry-labs/embers-kernel/issues/14), [model (#111)](https://github.com/bit-foundry-labs/embers-kernel/pull/111) and [seL4 capabilities](https://docs.sel4.systems/Tutorials/capabilities.html) | Describe what should happen to an operation admitted just before revocation. Identify the assumption that determines your answer. |
| Challenge the scheduler (intermediate, 2–5 hours) | [#4](https://github.com/bit-foundry-labs/embers-kernel/issues/4), [baselines (#119)](https://github.com/bit-foundry-labs/embers-kernel/pull/119) and [OSTEP scheduling](https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched.pdf) | Choose arrival times and CPU bursts for three tasks. Predict their dispatch order and compare waiting times under both policies. |
| Check mapping evidence (advanced, 3–6 hours) | [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) and [inventory checks (#126)](https://github.com/bit-foundry-labs/embers-kernel/pull/126) | Find where the checker rejects observations from different boots. Propose a host test for a mismatch the current fixtures miss. |
| Turn a paper into an experiment (research, 2–4 hours) | [#4](https://github.com/bit-foundry-labs/embers-kernel/issues/4), [research roadmap](docs/CONTRIBUTOR_ROADMAP.md) and [USENIX OSDI proceedings](https://www.usenix.org/conferences/byname/179) | Pick a resource policy, name a deterministic baseline and describe a measurement that would contradict the paper’s prediction in Embers. |

## Validation Lab

[Follow the project roadmap](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#project) from Rust boot to isolated services and AI workload experiments. Each target includes a test that would justify moving forward. Dates are provisional. The [reading list](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#library) pairs primary sources with hands-on research questions.

[![Interactive map of the 16 bootstrap stack pages checked in QEMU at e6ad1980](docs/assets/validation-lab-preview.svg)](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#overview)

[Explore the stack map](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#overview) to compare virtual and physical addresses for each 4 KiB page. [Inspect the five validation runs](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#runs) to see which checks passed on [`e6ad1980`](https://github.com/bit-foundry-labs/embers-kernel/commit/e6ad1980d6cab651bfea005fb621aa02e024a012) and what they leave open.

- **Review a change.** Pick a question in the [review queue](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#reviews), inspect the source and share your evidence in the linked GitHub issue. Use [private reporting](SECURITY.md) for suspected vulnerabilities.
- **Check progress.** The [research map](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#research) separates QEMU observations, host models and open questions. [GitHub activity](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#github) shows recent repository updates separately from the tested snapshot.

## The engineering idea

**Keep enforcement deterministic; keep intelligence outside the trusted kernel.**

- **Original microkernel:** target Rust `no_std`, x86-64 and reproducible QEMU experiments. This is not a Linux fork.
- **Capabilities, not ambient privilege:** explicit authority for memory, processes, IPC, and eventual compute resources; test revocation and stale-handle behavior.
- **AI-aware without AI in the kernel:** untrusted user-space services may propose scheduling or resource policies, but cannot grant themselves authority.
- **Bounded resources and fair fallback:** investigate CPU budgets, admission, latency, starvation, and safe recovery before attempting accelerator integration.
- **Evidence before claims:** compare proposed adaptations against deterministic baselines; measure IPC costs, tail latency, overhead, and failure behavior.

Embers Kernel is **separate from Emberglass OS**, a Linux-based Rust operating-system environment. They explore related questions but do not share a working kernel.

## Where the code actually stands

The default branch **boots a freestanding Rust `no_std` kernel in headless QEMU** and includes early exception handling and physical-frame bookkeeping. It is not yet a protected microkernel.

| Milestone | On `main` | Evidence |
| --- | --- | --- |
| M02: Rust boot | Limine loads the ELF, bounded COM1 diagnostics, `READY` | [#26](https://github.com/bit-foundry-labs/embers-kernel/pull/26) |
| M03: CPU exceptions | Kernel GDT/TSS/IDT; deliberate #UD, #PF and #DF QEMU tests | [#27](https://github.com/bit-foundry-labs/embers-kernel/pull/27) |
| M04: memory map | Validate Limine descriptors; bounded, unique physical-frame accounting | [#28](https://github.com/bit-foundry-labs/embers-kernel/pull/28) |
| M05: frame ledger | Fixed-capacity symbolic owners, cross-owner rejection and **permanent quarantine** | [#29](https://github.com/bit-foundry-labs/embers-kernel/pull/29) |
| Proposed research | Capability and AI-aware resource policy architecture | [ADR #3](https://github.com/bit-foundry-labs/embers-kernel/pull/3), [policy model #6](https://github.com/bit-foundry-labs/embers-kernel/pull/6), not kernel features |

**Not implemented:** kernel-owned page tables, hardware-enforced user/kernel isolation, ring-3 processes, syscalls, IPC, authenticated capability enforcement, DMA/IOMMU quiescence or a deterministic multitasking scheduler. Frame ledger owner IDs are internal demonstration labels, not secure process identities.

A passing QEMU or host-test check proves only the tested milestone. It does **not** establish hardware isolation, kernel-level capability enforcement, production security, scheduler superiority, or a functioning AI operating system.

**Current engineering boundary:** [M06 page-table transition contract](docs/PAGING_TRANSITION_V1.md) specifies the required memory mappings, frame reservations, failure behavior, and QEMU evidence before Embers can safely replace Limine's page-table root. It is a review proposal, not a completed milestone.

### Recent research and validation progress (December 18, 2026)

These results come from host models and QEMU experiments. Each row describes what was tested and what remains open.

| Area | Accomplishment | Evidence boundary |
| --- | --- | --- |
| Bootstrap stack | [Entry capture (#133)](https://github.com/bit-foundry-labs/embers-kernel/pull/133) and [pool exclusion (#134)](https://github.com/bit-foundry-labs/embers-kernel/pull/134) matched the 16 observed frames to bootloader-reclaimable memory outside the original pool on both QEMU profiles | Opt-in snapshots under inherited mappings. The [lifetime model (#132)](https://github.com/bit-foundry-labs/embers-kernel/pull/132) assumes a complete list of consumers. |
| Live paging observations | GDT, IDT, TSS and IST1 mapping observations in paused QEMU ([#80](https://github.com/bit-foundry-labs/embers-kernel/pull/80)) | Inherited mappings only; not a page-table transition or independent security review |
| Physical-frame accounting | Bounded Kani checks of allocation invariants and shared registry/ledger accounting ([#105](https://github.com/bit-foundry-labs/embers-kernel/pull/105), [#123](https://github.com/bit-foundry-labs/embers-kernel/pull/123)) | Host verification under finite harness assumptions |
| Boot admission | Concurrent host test of the production one-shot boot permit ([#124](https://github.com/bit-foundry-labs/embers-kernel/pull/124)) | Sampled schedules, not a weak-memory proof |
| Paging failure cases | Staged-entry failures, inherited-frame collision checks and synthetic dual-root IST1 mapping checks ([#102](https://github.com/bit-foundry-labs/embers-kernel/pull/102), [#108](https://github.com/bit-foundry-labs/embers-kernel/pull/108), [#125](https://github.com/bit-foundry-labs/embers-kernel/pull/125)) | Host tests, not live root replacement |
| Frame lifetime | Fail-closed lifetime requirements and stale CPU acknowledgment tests ([#109](https://github.com/bit-foundry-labs/embers-kernel/pull/109), [#122](https://github.com/bit-foundry-labs/embers-kernel/pull/122)) | Abstract evidence gates; no safe hardware reclamation established |
| Capability protocols | TLA+ mutation checks for revocation guards and Rust stale-handle/delegation experiments ([#111](https://github.com/bit-foundry-labs/embers-kernel/pull/111), [#113](https://github.com/bit-foundry-labs/embers-kernel/pull/113)) | Finite models, not kernel-enforced capabilities |
| Rust validation tooling | Dependency-free ELF program-header parser pilot ([#118](https://github.com/bit-foundry-labs/embers-kernel/pull/118)) | Host tooling; existing validators remain |
| Deterministic scheduling | Round-robin and FCFS baselines, bounded recommendation streaks and finite waiting observations ([#119](https://github.com/bit-foundry-labs/embers-kernel/pull/119)) | Synthetic host workloads, not a runtime scheduler or general fairness proof |

**M06 remains blocked on mapping lifetime and ownership.** The merged [inventory checks (#126)](https://github.com/bit-foundry-labs/embers-kernel/pull/126) reject mixed-boot records, and the [descriptor checker (#131)](https://github.com/bit-foundry-labs/embers-kernel/pull/131) compares the packaged kernel with the build. The complete two-root inventory is still synthetic. See [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) for the remaining requirements.

## Boot Embers in headless QEMU

**Development emulator only. Do not boot on physical hardware.** On Ubuntu or WSL2 Ubuntu, install Rust via [rustup](https://rustup.rs) and then:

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

The serial log should contain `READY: Embers Rust no_std entry reached.`. The intentionally halted kernel keeps QEMU running; stop the emulator with Ctrl+C. The measured emulator baseline is documented in [the Rust boot notes](rust-kernel/README.md): `-cpu max` is retained as a control profile and `qemu64` is the current minimum **tested emulator** model. This is not a minimum hardware requirement.

Run the pure-Rust memory and ownership tests independently of QEMU:

```bash
make rust-memory-test
make rust-ledger-test
```

For the four-mode exception smoke test, see [M03 exception instructions](rust-kernel/M03_EXCEPTIONS.md); for allocation and ownership semantics see [M04](rust-kernel/M04_PHYSICAL_MEMORY.md) and [M05](rust-kernel/M05_FRAME_LEDGER.md). The [CI workflows](.github/workflows/) run these against supported development-emulator configurations.

The earlier C prototype remains accessible as [historical PR #2](https://github.com/bit-foundry-labs/embers-kernel/pull/2). It is **not** required to build or execute the Rust kernel.

For the host-only policy experiment now on `main`, run `cargo test` in `experiments/rust-policy-guard`. [PR #6](https://github.com/bit-foundry-labs/embers-kernel/pull/6) records its development. This experiment does not execute a privileged Rust kernel.

## Learn by contributing

**First task · Trace one boot step in your browser.** Open [main.rs](rust-kernel/src/main.rs), find `kernel_entry`, then follow `check_boot_memory` into [boot_memory.rs](rust-kernel/src/boot_memory.rs). Where does Embers copy a Limine memory-map entry into a Rust value? Link the line and explain which values Embers can read later without following the bootloader’s pointer again.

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
