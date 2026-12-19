# Embers Kernel

**An open-source, Rust-first microkernel research project for AI-oriented operating systems.**

We're investigating what the kernel should control when applications and AI agents compete for CPU time, memory, and eventually accelerator resources. The aim is a small, predictable enforcement layer: capability-based authority, explicit resource budgets, isolation, and measurable performance.

[Start learning](docs/learning/README.md) · [Validation Lab](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site) · [Contribute](CONTRIBUTING.md) · [Research roadmap](docs/CONTRIBUTOR_ROADMAP.md) · [Open issues](https://github.com/bit-foundry-labs/embers-kernel/issues) · [Contributor launch milestone](https://github.com/bit-foundry-labs/embers-kernel/issues/24)

## Contribute to Embers

Whether you are studying operating systems or have years of systems engineering experience, you can help us investigate how a small kernel establishes trustworthy resource ownership. Start with a question, trace the evidence, and challenge an assumption.

- **New to kernels?** Explore the [Learning Lab](docs/learning/README.md) and the [research challenges](#research-challenges).
- **Experienced systems reviewer?** Our highest-priority independent review is [PR #80](https://github.com/bit-foundry-labs/embers-kernel/pull/80).
- **Researcher or Rust developer?** Follow the [M06 integration queue](https://github.com/bit-foundry-labs/embers-kernel/issues/110) for bounded experiments and unresolved invariants.

## Independent reviewers wanted

Embers is at a particularly consequential stage: we can boot our own Rust kernel, but we are still establishing the evidence needed to take ownership of its page tables safely. We are looking for systems engineers, security researchers and curious contributors who enjoy finding the counterexample that a passing test missed.

| Review area | Concrete starting point | Question to investigate |
| --- | --- | --- |
| x86-64 paging and exception safety | [#80](https://github.com/bit-foundry-labs/embers-kernel/pull/80), [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) | **Priority:** #80 is merged after self-review; required independent review remains outstanding. Inspect normal-boot assembly, implicit GDT accesses, packed TSS reads and the limits of inherited mapping evidence. |
| Rust memory ownership and concurrency | [#105](https://github.com/bit-foundry-labs/embers-kernel/pull/105), [#123](https://github.com/bit-foundry-labs/embers-kernel/pull/123), [#124](https://github.com/bit-foundry-labs/embers-kernel/pull/124) | Can allocation, rejection or concurrent admission violate an ownership invariant? |
| Formal methods and capability security | [#111](https://github.com/bit-foundry-labs/embers-kernel/pull/111), [#113](https://github.com/bit-foundry-labs/embers-kernel/pull/113) | Which assumptions separate the finite models from a real revocation protocol? |
| Evidence integrity and test design | [#126](https://github.com/bit-foundry-labs/embers-kernel/pull/126) (merged) | Can incomplete, stale or mutually consistent but incorrect observations pass the checks? |
| Physical-frame lifetime | [#132](https://github.com/bit-foundry-labs/embers-kernel/pull/132) (merged) | Can mappings remain correct while a live bootstrap-stack frame is reassigned? Which real borrowers are missing from the host model? |
| Scheduling research | [#119](https://github.com/bit-foundry-labs/embers-kernel/pull/119) | What adversarial workloads expose the limits of the deterministic baselines? |

A focused source review, reproducible counterexample or critique of a verification harness is valuable even without a code contribution. Some merged research changes were maintainer/self-reviewed rather than independently reviewed; retrospective review is welcome. Check the current [open PRs](https://github.com/bit-foundry-labs/embers-kernel/pulls) and [review standard](docs/CODE_REVIEW_STANDARD.md) before starting. No physical hardware or repository write access is required.

## Research challenges

Pick a small investigation and bring back evidence. These are entry points into existing research, not separate implementation mandates. Time estimates are suggestions for a first pass.

| Challenge | Starting point and reading | First contribution |
| --- | --- | --- |
| Follow the boot sequence (beginner, 1–2 hours) | [#89](https://github.com/bit-foundry-labs/embers-kernel/issues/89), [Rust boot notes](rust-kernel/README.md), [Limine protocol](https://github.com/limine-bootloader/limine-protocol) | Review the existing boot-map effort with its volunteer lead; identify one missing source link or assumption. |
| Break the capability model (intermediate, 2–4 hours) | [#14](https://github.com/bit-foundry-labs/embers-kernel/issues/14), [#111](https://github.com/bit-foundry-labs/embers-kernel/pull/111), [seL4 capabilities](https://docs.sel4.systems/Tutorials/capabilities.html) | Explain one counterexample or missing model assumption; optionally add a finite negative test. |
| Challenge the scheduler (intermediate, 2–5 hours) | [#4](https://github.com/bit-foundry-labs/embers-kernel/issues/4), [#119](https://github.com/bit-foundry-labs/embers-kernel/pull/119), [OSTEP scheduling](https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-sched.pdf) | Propose a fixed workload, predict its dispatch trace, compare observed waiting behavior and explain the limits. |
| Investigate mapping evidence (advanced, 3–6 hours) | [#110](https://github.com/bit-foundry-labs/embers-kernel/issues/110), [#126](https://github.com/bit-foundry-labs/embers-kernel/pull/126), [paging contract](docs/PAGING_TRANSITION_V1.md) | Identify one missing or misleading observation and propose a reproducible host-only negative test. Coordinate against current work. |
| Translate a paper into an experiment (research, 2–4 hours) | [#4](https://github.com/bit-foundry-labs/embers-kernel/issues/4), [research roadmap](docs/CONTRIBUTOR_ROADMAP.md), [USENIX OSDI proceedings](https://www.usenix.org/conferences/byname/179) | Select a peer-reviewed systems paper relevant to resource policy; explain its mechanism, assumptions, applicability, and one falsifiable experiment. |

**How to participate:** Comment on the linked issue with your chosen question and intended scope before starting. A review can be an issue or PR comment; a reproducible test or research note can become a focused PR against current main. Include the exact source revision, references, expected versus observed behavior (if tested), reproduction steps and limitations. A useful negative result is welcome. Browser-only review is fine; Rust experiments should use the repository's documented test targets.

These challenges do not authorize privileged page-table writes, CR3 replacement, physical reclamation or accelerator integration. Keep research models distinct from runtime guarantees. For longer-term involvement, see [community roles](docs/CONTRIBUTOR_ROLES.md): sustained review and research contributions can lead to core contribution and, by explicit invitation and trust, maintainership.

## Validation Lab

[![Preview of the Embers Kernel Validation Lab](docs/assets/validation-lab-preview.svg)](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site)

[Open the Embers Kernel Validation Lab](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site) to connect research questions, architectural decisions, protocol assumptions, tasks, code, CI evidence, QEMU results, risks, and the next smallest safe implementation step. Use the lab as a research navigation aid: start with an architectural question, follow its assumptions to the relevant source and evidence, then return to GitHub to report a finding. GitHub remains the source of truth for current review and CI status; the lab preview does not establish that pending hardware or protocol decisions are settled.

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

The following changes have merged. Their evidence classes are deliberately separated from implemented kernel functionality.

| Area | Accomplishment | Evidence boundary |
| --- | --- | --- |
| Live paging observations | GDT, IDT, TSS and IST1 mapping observations in paused QEMU ([#80](https://github.com/bit-foundry-labs/embers-kernel/pull/80)) | Inherited mappings only; not a page-table transition or independent security review |
| Physical-frame accounting | Bounded Kani checks of allocation invariants and shared registry/ledger accounting ([#105](https://github.com/bit-foundry-labs/embers-kernel/pull/105), [#123](https://github.com/bit-foundry-labs/embers-kernel/pull/123)) | Host verification under finite harness assumptions |
| Boot admission | Concurrent host test of the production one-shot boot permit ([#124](https://github.com/bit-foundry-labs/embers-kernel/pull/124)) | Sampled schedules, not a weak-memory proof |
| Paging failure cases | Staged-entry failures, inherited-frame collision checks and synthetic dual-root IST1 mapping checks ([#102](https://github.com/bit-foundry-labs/embers-kernel/pull/102), [#108](https://github.com/bit-foundry-labs/embers-kernel/pull/108), [#125](https://github.com/bit-foundry-labs/embers-kernel/pull/125)) | Host tests, not live root replacement |
| Frame lifetime | Fail-closed lifetime requirements and stale CPU acknowledgment tests ([#109](https://github.com/bit-foundry-labs/embers-kernel/pull/109), [#122](https://github.com/bit-foundry-labs/embers-kernel/pull/122)) | Abstract evidence gates; no safe hardware reclamation established |
| Capability protocols | TLA+ mutation checks for revocation guards and Rust stale-handle/delegation experiments ([#111](https://github.com/bit-foundry-labs/embers-kernel/pull/111), [#113](https://github.com/bit-foundry-labs/embers-kernel/pull/113)) | Finite models, not kernel-enforced capabilities |
| Rust validation tooling | Dependency-free ELF program-header parser pilot ([#118](https://github.com/bit-foundry-labs/embers-kernel/pull/118)) | Host tooling; existing validators remain |
| Deterministic scheduling | Round-robin and FCFS baselines, bounded recommendation streaks and finite waiting observations ([#119](https://github.com/bit-foundry-labs/embers-kernel/pull/119)) | Synthetic host workloads, not a runtime scheduler or general fairness proof |

| Mapping capture integrity | Mixed-boot and incomplete inventory rejection, plus inherited-root QEMU capture checks ([#126](https://github.com/bit-foundry-labs/embers-kernel/pull/126)) | Synthetic two-root model and separate live single-root LOAD observations; no live replacement root |
| Bootstrap stack retention | Counterexample separating mapping survival from frame ownership ([#132](https://github.com/bit-foundry-labs/embers-kernel/pull/132)) | Host-only ordered trace with one CPU and one modeled borrower; no actual handoff or reclamation |

**Current frontier:** M06 pre-write integration. The merged #126 and #132 experiments strengthen evidence requirements without satisfying the privileged transition gate. Physical writes and CR3 replacement remain blocked; coherent capture provenance, actual frame authority and mapping lifetimes require further evidence. Follow [issue #110](https://github.com/bit-foundry-labs/embers-kernel/issues/110) for the live integration status.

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

New to kernels or Rust systems programming? Start with the [Embers Kernel Learning Lab](docs/learning/README.md): three short, evidence-based exercises on the boot path, memory ownership, and reviewing `unsafe` Rust. Browser-only source review is welcome; no privileged code changes or physical hardware are needed. See the [contributor test selection guide](CONTRIBUTING.md#run-the-right-checks-before-opening-a-pr) if you choose to run tests.

## Help build it

We're looking for contributors interested in **Rust systems programming, kernel bring-up, x86-64/QEMU, capability security, IPC, concurrency, scheduling, model checking, and reproducible benchmarks**.

Start with a narrow, verifiable contribution, whether you are learning the codebase or reviewing advanced work:

- **Documentation learning and review:** [Trace the Rust boot path (#89)](https://github.com/bit-foundry-labs/embers-kernel/issues/89). Contributor `archweave` has volunteered to lead the requested map; offer a source-linked review or coordinate on the issue instead of opening a duplicate PR.
- **Completed reproducibility example:** [Ubuntu/QEMU reproduction (#8)](https://github.com/bit-foundry-labs/embers-kernel/issues/8) was completed by merged [PR #87](https://github.com/bit-foundry-labs/embers-kernel/pull/87). The [Ubuntu 26.04 evidence](rust-kernel/README.md#ubuntu-2604-reproduction-record-issue-8) is available to study or independently reproduce, but #8 is no longer an open contribution task.
- **Independent review:** The [M06 pre-write integration queue (#110)](https://github.com/bit-foundry-labs/embers-kernel/issues/110) tracks remaining security-review questions and historical integration evidence. Browse [open pull requests](https://github.com/bit-foundry-labs/embers-kernel/pulls?q=is%3Apr+is%3Aopen), confirm the current head and review status, and coordinate on the PR before reviewing. Merged boot-map changes do not establish physical-frame authority, mapping lifetime, or readiness for privileged page-table writes.

For deeper research, see the [capability threat-model task](https://github.com/bit-foundry-labs/embers-kernel/issues/12) and the [contributor-launch milestone](https://github.com/bit-foundry-labs/embers-kernel/issues/24).

Read [the contribution guide](CONTRIBUTING.md), [research roadmap](docs/CONTRIBUTOR_ROADMAP.md), [review standard](docs/CODE_REVIEW_STANDARD.md), and [Code of Conduct](CODE_OF_CONDUCT.md). Comment on an issue before undertaking substantial work.

## Reviewers and future maintainers

Want to help strengthen Embers without writing kernel code? **Independent technical reviews are contributions**, especially reviews of paging, unsafe Rust, capability protocols, and reproducible QEMU tests. Public review comments do not require repository write access.

**Start with a concrete review:** Find an active question in the [M06 integration queue](https://github.com/bit-foundry-labs/embers-kernel/issues/110) or browse [open pull requests](https://github.com/bit-foundry-labs/embers-kernel/pulls?q=is%3Apr+is%3Aopen). Check the latest commit, identify an invariant or negative test to inspect, and comment with the exact evidence and remaining limitations. Coordinate before beginning an extensive review, particularly on draft PRs.

**Grow through demonstrated work:** Anyone can contribute; reviewers who demonstrate careful judgment across changes may request **community-reviewer recognition** using the [public role-interest template](https://github.com/bit-foundry-labs/embers-kernel/issues/new?template=role_interest.md), linking their work. Recognition requires the volunteer's consent and a recorded maintainer decision, and grants no automatic GitHub privileges. A future maintainer appointment separately requires sustained trust, explicit invitation, defined responsibilities, and a deliberate least-privilege access decision.

Read the [community roles and selection process](docs/CONTRIBUTOR_ROLES.md) and the [review standard](docs/CODE_REVIEW_STANDARD.md). No open role promises repository access, employment, or compensation.

## License and stewardship

An experimental open-source project stewarded by [Bit Foundry Labs](https://github.com/bit-foundry-labs), licensed under [Apache-2.0](LICENSE). See [governance](docs/GOVERNANCE.md) and [security policy](SECURITY.md). Contributions are welcome; participation does not imply funding, employment, or publication credit.
