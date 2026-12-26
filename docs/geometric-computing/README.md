# Geometric and emergent computing

**Research charter · 25 December 2026 · host models only**

Can a change in who can exchange work, what each node observes, or how far a message travels improve coordination at fixed cost? A diagram earns a place in an experiment only when it changes a transition, constraint, representation or measurable cost. Redrawing an unchanged graph is a negative control.

Start with [the exact 16-node comparison](D0.md) and its [raw fixture](reference.csv). Then read the [literature and mathematical taxonomy](REVIEW.md) and [experiment and Lab plan](PROTOCOLS.md). These are research questions under [#4](https://github.com/bit-foundry-labs/embers-kernel/issues/4). The [contributor roadmap](../CONTRIBUTOR_ROADMAP.md) retains engineering priority.

## Audit and scope

Snapshot [2ce9d92](https://github.com/bit-foundry-labs/embers-kernel/tree/2ce9d926e232da7fa49cd158746d9761ad50e0b3). Targeted source and documentation review, without a fresh kernel boot.

| Area | Evidence and consequence |
| --- | --- |
| Execution | [Roadmap](../CONTRIBUTOR_ROADMAP.md) records M02–M05 boot, exceptions, memory map and single-writer ownership. [M06](../PAGING_TRANSITION_V1.md) specifies a transition. The [stack lifetime question](https://github.com/bit-foundry-labs/embers-kernel/issues/110) and PRs #138–141 on descriptor and entry evidence take precedence. No SMP or hardware isolation assumption here. |
| Existing experiments | [Scheduler](../../experiments/scheduler-baseline/README.md) has one-tick RR and FCFS. [Wait tests](../../experiments/scheduler-baseline/tests/wait_bound.rs) inspect runnable gaps. Its [workflow](../../.github/workflows/scheduler-baseline.yml) does not validate D0. Open [#130](https://github.com/bit-foundry-labs/embers-kernel/pull/130) proposes an independent trace check. Preserve queue ordering and horizon rejection. [Policy guard](../../experiments/rust-policy-guard/README.md) treats admission separately. |
| Research | Extend [comparisons](../RESEARCH_COMPARISONS.md) without depending on the proposed [#129 atlas](https://github.com/bit-foundry-labs/embers-kernel/pull/129). Keep IPC guarantees [#40](https://github.com/bit-foundry-labs/embers-kernel/issues/40) and revocation [#14](https://github.com/bit-foundry-labs/embers-kernel/issues/14) separate from simulated transfers. |
| Validation Lab | The live [research map](https://embers-kernel-validation-lab.brittneyleighb.chatgpt.site/#research) already labels scheduling a host model. Timeline, reading list, stack evidence, reviews and GitHub activity are separate views. [#137](https://github.com/bit-foundry-labs/embers-kernel/pull/137) concerns the preview. Add a future research entry, leaving boot evidence and its saved state alone. |

No dispatch into the kernel, hardware access, inference, new dependency or automatic promotion. A proposed work move grants no authority. In a future system the kernel must validate capabilities, budgets and lifetime before admission. A message timeout cannot free a DMA buffer. Any integration requires separate design review and explicit approval.

## Question registry, priorities and contributor milestones

| Order | Question and feasibility | Next contribution and decision gate |
| --- | --- | --- |
| D0 → D1 | Does lower hop count survive wiring, routing and failures? High for exact small graphs, limited by combinatorial cuts at scale. | Reproduce D0 independently in Rust. Check link relabeling and a second layout before D1. Publish cost reversals. |
| C0 → C1 | Can local balancing reduce worst waits without migration storms? High for bounded traces, medium for progress arguments. | Find the smallest stuck or cycling state. Match no-transfer and stealing controls. Reject lost work, duplicate ownership or worse starvation before tuning. |
| A | Does distance add predictive value after deadline and affinity controls? Medium. Requires a defensible service and migration model. | Add periodic reference traces and verify hand-computed schedules before comparing placements. Drop geometry if ablation yields identical decisions. |
| B | Does recursion save cross-domain messages at equal capacity? Medium. Sensitive to partition quality. | Build a conventional hierarchy control and inject one failed coordinator. Count recovery traffic and stranded jobs. |
| E | Can a simulated wave operator support a bounded service contract? Low for OS impact, feasible for a numerical study. | Reproduce an analytical mode with a convergence study. Stop before device claims without calibration and end-to-end measurements. |

D and C can share one graph while varying one cause at a time. Their intersection offers a candidate contribution, a reproducible map of when the preferred network changes once migration delay, locality and stale state enter. Existing routing and balancing research makes novelty an open question. A scheduling change is premature while these costs are unmeasured.

## Provenance and publication

Record the source, maker or community when known, historical context, restrictions, permitted use, abstraction and what that abstraction discards. Separate a creator's explanation from an observer's reconstruction. Consult community protocols before reproducing or naming designs. Omit restricted or uncertain material. This pilot uses synthetic graphs only.

A crop formation can prompt a synthetic family of concentric rings with variable spoke spacing. Compare equal-cost rewiring. Nothing about origin, intent or physical effects follows. A natural branching pattern can motivate local reinforcement, subject to the same control. Do not transfer meaning between traditions.

Keep protocols, exclusions, revisions and negative runs in GitHub. For a future Aporia or private Obsidian entry, link a source to a mechanism, a test and its counterexample with typed relations such as “motivated”, “tested under” and “failed under”. Example: Physarum transport → adaptive conductance → fixed-budget network → partition after pruning. The last edge is a proposed failure test. Never infer historical transmission from resemblance or publish private notes.
