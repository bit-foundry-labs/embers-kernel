---
type: research-index
project: Embers Kernel
status: active
github_matrix: docs/research/ARCHITECTURE_MATRIX.md
---

# Embers Research Atlas

## Foundation first
- [[Address Space Ownership]]: live x86-64 paging, exception paths, TSS/IST and safe transitions.
- [[Capability Revocation]]: logical invalidation, outstanding admissions, quiescence.
- [[IPC Authority]]: rights checks, message transfer, endpoint ownership.
- [[Deterministic Scheduling]]: bounded budgets, fairness, safe fallback.

## Future experiments
- [[Hardware Quiescence]]: DMA/IOMMU/device completion; logical revocation is not cancellation.
- [[AI Policy Trust Boundary]]: model recommendations cannot create privileged authority.

## Working rule
A paper supplies a hypothesis or established mechanism; a passing host test supplies host evidence; a QEMU run supplies emulator evidence; none alone establishes a general security guarantee.

Architecture comparison: https://github.com/bit-foundry-labs/embers-kernel/blob/main/docs/research/ARCHITECTURE_MATRIX.md

## Next research question
Which live mappings and exception-entry dependencies must remain valid before any kernel-controlled page-table switch?
