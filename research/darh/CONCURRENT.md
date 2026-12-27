# Concurrent borrower handoff (DARH v4)

This is a separate host-only bounded protocol experiment, motivated by the
prior adaptive resource-management and regenerative-computing research:
retirement is a guarded transition, not a consequence of elapsed time.
It neither implements a kernel synchronization primitive nor composes the
physical interval predicate or v3 publication model.

## Contract

A sampled handle is **pending**, and gives no memory access permission.
Activation atomically checks admission-open and the full logical generation.
Closing admission prevents subsequent activations. Existing active borrowers
must individually release before a logical retirement-review marker can be
published. Reopening advances the generation, not the physical allocation,
and old pending handles can survive; they must not activate in a new generation.

Two labeled borrowers, three generations (0–2), three phases, atomic abstract
actions, no fairness or time assumptions. No physical reads/writes, resource
reuse, interrupts, DMA, root changes, or hardware memory ordering are modeled.

## Negative controls

- wrapped: replace full-generation comparison with modulo-2 comparison;
  a generation-0 pending handle can activate at generation 2 (ABA).
- lateAdmission: allow pending handles to activate after admission closes,
  including after a review marker is published.
- ignoreSecond: check only borrower 0 before publishing review.

Witness invariants are intentionally false: they show a review is reachable,
both borrowers can be active simultaneously, and a stale generation-0
pending handle is reachable in generation 2. These are not safety failures.

Run `python3 research/darh/concurrent_reference.py` or
`TLA_DOWNLOAD=1 bash research/darh/check_concurrent.sh` (pinned TLC 1.7.4).
The script checks equal distinct-state counts, three named safety
counterexamples, and three named reachability witnesses.

## Implementation boundary

A real implementation needs a linearizable admission/activation operation,
release/acquire ordering and a defined quiescence protocol, complete borrower
inventory (including interrupt/NMI, aliases, other CPUs and DMA if applicable),
non-wrapping generation or a justified wrap/reuse discipline, and integration
with v3 freshness and physical-frame dependencies. No liveness claim is made:
a never-releasing borrower can block indefinitely, which is fail-closed.
The review marker is not a reclaim authority; M06, Section D and #149
remain governed by their independent evidence gates.
