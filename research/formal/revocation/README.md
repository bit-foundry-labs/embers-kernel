# M01: Split-phase revocation, finite two-core model

**Research experiment, not a kernel or hardware proof.** This models two independent core actors, a finite generation-tagged handle, two held operations, and one simulated accelerator with an optional permanent hang.

## What each file does

- **RevocationBuggy.tla** intentionally permits Core A to commit a cached authorization after Core B revokes it. TLC should produce a counterexample to NoLateCommit.
- **RevocationSafe.tla** requires admission to acquire a tracked hold atomically, closes admission on revoke, and does not permit physical reclamation until CPU holds drain and a simulated device is quiesced.
- The Safe model also explores a stale handle after one generation increment, hung device quarantine, and unrelated work that remains enabled.
- **check_reference.py** is a standard-library-only exhaustive explorer of a companion Python state machine. It does not parse or execute the TLA+ model.

## Run Python companion without downloading anything

    python3 research/formal/revocation/check_reference.py

Expected results: the unsafe trace should include Core A validate, Core B revoke, then Core A commit cached authorization; the corrected Python companion should explore **630** states without violating its assertions. This number applies to the Python companion, not to the TLA+ TLC search.

## Run actual TLA+ TLC model checker

Java 11+, curl and sha256sum required. TLC release **v1.7.4** is pinned; the script verifies the downloaded JAR's SHA-256 before execution.

    cd research/formal/revocation
    TLA_DOWNLOAD=1 bash check_tlc.sh

If a checked JAR already exists:

    TLA_TOOLS_JAR=/absolute/path/to/tla2tools.jar bash check_tlc.sh

The script expects RevocationSafe to pass and RevocationBuggy to fail *specifically* on NoLateCommit. It then creates three temporary **mutations of the actual safe TLA+ module**, rechecks each with the same SHA-256-verified TLC JAR, and requires the indicated invariant to fail:

| Deliberately removed guard | Required TLC failure |
| --- | --- |
| Admission phase must still be Active | NoPostRevokeAdmission |
| Handle generation must match the live slot | NoStaleHandleAdmission |
| Device must be Idle before quiescence | NoEarlyReclaim |

`check_mutations.py` matches exact action-scoped source snippets once; if the model changes, mutation generation fails instead of silently checking the wrong line. The run writes individual TLC counterexample logs to `.check-logs/mutant-*.log` and fails if a mutant passes, times out, or produces a different error. Run `python3 research/formal/revocation/check_mutations.py --self-test` to validate the mutation anchors **without** claiming to have run TLC.

These tests show the bounded model checker remains sensitive to three particular missing guards; they do **not** prove the safe model is complete, establish a runtime Rust revocation implementation, or authenticate actual accelerator quiescence. A successful Python companion run **does not** establish that TLC parsed or checked the TLA+ files.

## Two-section release after revocation

Can A change owners while B still has a device operation? The separate
[SectionRelease model](SectionRelease.tla) starts with one admitted operation
per extent. Close blocks new work on the pair. Admission and subsequent
allocation are outside this model. The original RevocationSafe checks remain
in place.

Two distinct extents may share an effect path. Until a trusted observation
establishes separation, the guard waits for both. For each required extent
it checks CPU release, device retirement, deferred copy completion and a
current translation acknowledgement. A cancellation request changes none
of those facts. The copy obligation exists from the start, so the gap between
retirement and callback execution cannot look empty.

Run the same pinned TLC command above. The safe configuration checks TypeOK
and NoOldEffect against outstanding effects and actual coupling. The checker
keeps deadlock detection enabled for this module and permits stuttering at
full reuse. Inspect `.check-logs/section-*.log` for the traces.

| Configuration | Expected result |
| --- | --- |
| none | No invariant violation. The reference run visited 9,904 distinct states. |
| localOnly | Ignoring coupling can expose A to work on B. |
| cancelIsDrain | A request to stop can precede retirement. |
| skipCopy | A retired command can leave a software copy outstanding. |
| staleAck | An old epoch cannot certify the current translation. |

The four fault settings must each violate NoOldEffect. Two additional runs
with faults disabled negate desired outcomes and require TLC to reach them.
The partial witness reuses A while an independent B is still outstanding
with cancellation requested. The shared witness reuses both after draining.
These traces establish possibility, not eventual progress.

This is one bounded handoff with fixed topology, truthful evidence, two
receipt epochs and no newly spawned effects. There is no fairness, hardware
or performance claim. If an old operation can acquire an untracked alias,
or a provider cannot attest its scope, the model cannot justify a split.
Review the distinction between completion and finality alongside
[QUIETUS (preprint)](https://arxiv.org/abs/2612.04862) and the
[railway sequential release study](https://doi.org/10.1007/978-3-319-17581-2_15).

## Can an independent section stay blocked forever?

A reachable partial release answers "can it happen?" The companion
`ReleaseProgress.tla` asks "must it happen if separation persists?"
Start after admission closes. B never retires. A can drop its CPU hold,
retire its device operation, finish the deferred copy after retirement and
receive the current translation acknowledgement. Up to two edits may
change or preserve actual coupling. A truthful snapshot can become stale.

The candidate compares the full revision and publishes ownership in one
atomic transition. A fence excludes later edits by the old owner.
`NoOldEffect` checks actual coupling independently of the snapshot.
`IndependentProgress` requires eventual reuse of A if the two sections
eventually remain independent. Weak fairness requires continuously enabled
local drain, observation and publication steps to be served. B and edits
have no fairness assumptions. Stuttering is allowed.

The same runner checks the exit code and diagnostic for each case.
A negative control passes the harness only when TLC finds the specified
failure. See `.check-logs/progress-*.log` for local traces.

| Policy | Edit limit | Expected result |
| --- | ---: | --- |
| checked | 2 | Both properties hold in 291 reachable states |
| cached | 0 | Holds under fixed coupling |
| cached | 1 | Safety fails after separation becomes stale |
| oneBit | 1 | Holds before wraparound |
| oneBit | 2 | Safety fails when revisions 0 and 2 compare equal |
| noFence | 1 | Safety fails when an edit follows publication |
| whole | 2 | Progress fails while B remains busy |
| checked without observation fairness | 2 | Progress fails if observation is never served |

Independent count for the first row. A has 2 CPU states, 3 ordered
device/copy states and 2 acknowledgement states. At revision r each of
two actual coupling values admits one unknown snapshot, one fresh
snapshot and two possible readings per earlier revision. This gives
12 × (4 + 8 + 12) pre-release states plus one released state per revision.

The finite edit bound forces eventual stability. Weak fairness supplies
no deadline. The model assumes the fence, complete tracking and atomic
publication. It does not implement them or cover unbounded churn, weak
memory or hardware completion. See Lamport's [Specifying Systems](https://lamport.azurewebsites.net/tla/book.html)
for the distinction between safety and liveness.

## Rust publication decision cross-check

The runner also requires rustc with edition 2021 support. It exports the
checked two-edit graph using pinned TLC and compiles a dependency-free
host probe. For every source state, an edge changing A from unreleased
to released supplies the expected decision. The Rust predicate receives
a snapshot and local clearance evidence, never the actual coupling.
It must agree at all 291 states, including the three permitted sources.
Ignoring revision freshness must yield six extra permits, comparing
parity two. These are disagreements with the strict policy. Some stale
observations happen to remain true. A separate oracle checks that three
of the six and one of the two occur while B can actually reach A in the
model. The oracle also rejects any coupled permit by the checked guard.
These counts describe reachable states, not hardware failure rates. The parser depends on this TLC version and config.

This compares publication eligibility only. It does not check the other
Rust transitions, obtain real kernel traces or establish liveness in Rust.

## Invariants modeled

- No untracked commit after a revocation; previously admitted tracked work may finish.
- No *new* admission after logical closure; no admission using stale slot generation after reuse.
- No physical reclamation while CPU holds or simulated device access remains outstanding.
- Quarantined memory is never reassigned unless the device is quiesced.
- Unrelated progress actions remain available without implying zero latency or any liveness theorem.

## Security scope / assumptions

Trusted caller identity, protected capability storage and atomic kernel actions are assumed rather than implemented. There is no real derivation tree, IPC, userspace isolation, TLB/IOMMU/PASID behavior, DMA fence, or trusted hardware reset. The explicit ResetDevice transition models a reset *only if* it can prove safe quiescence on a selected device; without it, hanging work may remain quarantined forever. The model does not assert unconditional liveness or production fairness.

**Next work:** connect Rust CapTable authorization, held admissions, logical revocation tickets, and physical memory-grant quiescence; test revocation racing with cached ValidatedPolicy from PR #11. Do not merge security-critical kernel changes based only on abstract model checks.

Design [ADR-0004](https://github.com/bit-foundry-labs/emberglass-kernel/blob/docs/adr-0001-ai-progressive-microkernel/docs/adr/0004-split-phase-capability-revocation.md), tracked by [Issue #14](https://github.com/bit-foundry-labs/emberglass-kernel/issues/14).

Primary tools reference: https://github.com/tlaplus/tlaplus/blob/master/USE.md
