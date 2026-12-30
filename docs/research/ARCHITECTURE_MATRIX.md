# Embers architecture research matrix

Status: research inventory, not an approved implementation plan. Updated 2026-12-17.

## Method

Compare mechanisms by **invariant and workload**, not by OS popularity. For every candidate record: original paper or specification, implementation link, threat model, assumptions, license, empirical evidence, alternatives, and an Embers-specific experiment. Distinguish *adopt*, *adapt*, *reject*, and *investigate*. No candidate grants authority to modify live paging, reclaim resources, or enter ring 3 without separately reviewed evidence.

| Area | Research references and implementations | Candidate mechanism | Principal tradeoff / question | Embers disposition |
| --- | --- | --- | --- | --- |
| x86-64 paging | Intel SDM Vol. 3; Linux x86 memory management; seL4 | Explicit mapping ownership, checked page-table transitions | What mappings remain live during exceptions and stack switching? | **Investigate first**; current page-table ownership gates remain |
| Capability authority | seL4 capability model; Zircon handles; CHERI architecture | Typed, least-privilege authority distinct from object IDs | Can delegation and stale-handle rejection remain bounded? | Investigate with independent models and negative tests |
| Revocation | seL4 revoke; epoch-based reclamation literature | Split logical invalidation, admission rejection, quiescence and reclaim | Software revocation does not imply DMA/device cancellation | Research only; no physical reclamation claim |
| IPC | L4/seL4 IPC; Mach ports; Zircon channels | Bounded message passing with explicit rights | Fast path vs authority validation and ownership transfer | Investigate after address-space isolation |
| Scheduling | Linux CFS/EEVDF docs; seL4 MCS; real-time scheduling literature | Deterministic budgets and fallback | Fairness, deadline behavior, tail latency under overload | Compare reproducible baselines |
| Rust kernel engineering | Redox; Theseus; Tock | Minimal audited unsafe boundaries | Rust safety does not prove hardware or concurrency invariants | Adopt Rust-first policy; review each unsafe contract |
| Recovery | MINIX 3; QNX literature | Isolated restartable services | In-flight resource references during crash/restart | Future research |
| Multicore | Barrelfish; Linux synchronization | Explicit ownership, measured contention | Scalability vs predictable worst-case behavior | Defer until single-core invariants established |
| AI-aware scheduling | Systems scheduling literature; bounded control theory | Untrusted user-space recommendations validated by kernel | Can adaptation improve outcomes without violating hard budgets? | Future experiment; no inference in kernel |
| Accelerator isolation | IOMMU vendor specifications; DMA isolation research | Device-aware admission and teardown | Queued work may survive logical revocation | Defer hardware claims until device protocol specified |

## First decision gate: paging and isolation

**Research question:** What evidence is necessary before Embers may safely own and modify live x86-64 page tables?

**Invariants to test:**
1. Every live executable, interrupt-handler, GDT/TSS, IST, and active stack mapping remains valid throughout a transition.
2. Mapping ownership is explicit; no unowned frame can be reclaimed or remapped.
3. Arithmetic, descriptor provenance, and address canonicality are checked before use.
4. A rejected transition leaves the prior mapping state intact.
5. QEMU observations, host harnesses, and formal models are reported as different evidence classes.

**Next bounded experiment:** Inventory current paging-transition assumptions and existing QEMU negative tests; identify one missing observation or counterexample before implementing page-table mutation. Preserve existing safety gates.

## Research note format (Obsidian-compatible)

Use one Markdown note per mechanism, linked by stable title:

```yaml
---
type: kernel-research
system: seL4
subsystem: capability-security
status: investigating
decision: undecided
source_url: https://sel4.systems/
github_path: docs/research/ARCHITECTURE_MATRIX.md
---
```

Sections: **Question**, **Invariant**, **Mechanism**, **Assumptions**, **Evidence**, **Counterexample**, **Licensing**, **Embers experiment**, **Related notes**, **Decision**.

Suggested Obsidian links: [[Capability Revocation]], [[Address Space Ownership]], [[IPC Authority]], [[Deterministic Scheduling]], [[Hardware Quiescence]], [[AI Policy Trust Boundary]].

## Source starting points

- seL4: https://sel4.systems/ ; https://github.com/seL4/seL4
- Intel SDM: https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html
- Linux kernel docs: https://docs.kernel.org/
- XNU: https://github.com/apple-oss-distributions/xnu
- Zircon: https://fuchsia.dev/fuchsia-src/concepts/kernel
- CHERI: https://www.cl.cam.ac.uk/research/security/ctsrd/cheri/
- Redox: https://gitlab.redox-os.org/redox-os
- Theseus: https://github.com/theseus-os/Theseus
- Tock: https://github.com/tock/tock
- Barrelfish: https://barrelfish.org/
- NIST SSDF: https://csrc.nist.gov/pubs/sp/800/218/final

These are discovery links, not evidence that every proposed mechanism has been validated for Embers. Check paper versions, benchmark environments, and licenses before adoption.
