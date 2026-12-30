# DARH: review-token freshness across dependency changes

The interval experiment in this directory checks a supplied snapshot. It
cannot ensure the snapshot remains valid between validation and publication.
This separate, finite TLA+ experiment asks whether a **live review token**
can exist while a physical dependency is outstanding or the observed
revision is stale. It adapts the repository's split-phase revocation and
sequential-release research to the stack candidate versus its containing
descriptor.

## Protocol and assumptions

- The experiment models a single bootstrap stack candidate or the larger
  descriptor containing an always-active page-table root. The descriptor
  cannot obtain a review token.
- KernelState movement, RSP departure, closure of borrower admission,
  borrower drain, and changes to an unknown alias are abstract events.
  Mapping and stack capacity preparation are outside this model.
- Each modeled change increments a bounded revision and atomically
  invalidates a previously published review token. Observations are truthful
  by construction. Closure prevents new modeled borrowers, but an alias can
  still change after closure. Publication compares the complete sampled
  revision and publishes in a single modeled transition.
- No state allows reuse; a review token is evidence for review only. The old
  stack and all other implicated frames remain reserved. No release, writes,
  TLB invalidation, interrupt handling, or executable handoff occurs.
- Identity and atomic updates are requirements, not runtime mechanisms.
  Model the revision as a nonwrapping integer with seven allowed changes;
  no actual concurrency, weak-memory behavior, or real DMA is verified.

## Adversarial controls

| Policy | Expected check |
| --- | --- |
| checked | TypeOK and ReviewSound hold |
| cached | ReviewSound fails when an alias appears after observation |
| noInvalidate | ReviewSound fails when an existing review token survives an edit |
| omitRoot | ReviewSound fails after publication for the shared descriptor |
| checked plus NoPublishWitness | Counterexample establishes a reachable review token |
| checked plus NoInvalidationWitness | Counterexample establishes a reachable invalidation |

The independent Python state exploration measured 1,200 distinct states for
the checked policy, including three live-review states and ten states with
an invalidation witness. It found counterexamples for all three weakened
policies. These are finite state counts, not event frequencies or measured
security performance. TLC is required to check the actual specification and
the state-count comparison.

## Reproduction

    python3 publication_reference.py
    TLA_DOWNLOAD=1 bash check_publication.sh

Use the same SHA-256-pinned TLC 1.7.4 binary as the existing
[revocation research](../formal/revocation/README.md). The checker requires a
successful model check with the exact distinct-state count and the precise
named invariant violations for each negative or positive-witness run. A
timeout, parser error, or unrelated invariant breach fails the harness.
The model deliberately permits stuttering and makes no liveness or
fairness assertion.

Related [M06 gate #110](https://github.com/bit-foundry-labs/embers-kernel/issues/110).
This work does not unblock Section D, #149, or privileged execution.
