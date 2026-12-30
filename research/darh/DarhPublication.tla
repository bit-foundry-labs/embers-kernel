------------------------- MODULE DarhPublication -------------------------
EXTENDS Integers
CONSTANTS Policy, MaxRevision
ASSUME Policy \in {"checked", "cached", "noInvalidate", "omitRoot"}
ASSUME MaxRevision \in 5..8

VARIABLES target, deps, revision, sample, published, invalidated
vars == <<target, deps, revision, sample, published, invalidated>>

Targets == {"stack", "descriptor"}
DepType == [moved : BOOLEAN, rspLeft : BOOLEAN, sealed : BOOLEAN,
            borrower : BOOLEAN, alias : BOOLEAN]
SampleType == [rev : (-1)..MaxRevision, clear : BOOLEAN, sealed : BOOLEAN]

TypeOK ==
    /\ target \in Targets
    /\ deps \in DepType
    /\ revision \in 0..MaxRevision
    /\ sample \in SampleType
    /\ published \in (-1)..MaxRevision
    /\ invalidated \in BOOLEAN

Init ==
    /\ target \in Targets
    /\ deps = [moved |-> FALSE, rspLeft |-> FALSE, sealed |-> FALSE,
                borrower |-> TRUE, alias |-> FALSE]
    /\ revision = 0
    /\ sample = [rev |-> -1, clear |-> FALSE, sealed |-> FALSE]
    /\ published = -1
    /\ invalidated = FALSE

LocalClear == deps.moved /\ deps.rspLeft /\ ~deps.borrower /\ ~deps.alias
ActualClear == LocalClear /\ target = "stack"
ObservedClear == LocalClear /\ (target = "stack" \/ Policy = "omitRoot")

\* An edit and invalidation of the published review token are one action.
\* No action grants memory reuse or changes the inherited page-table root.
Edit(new) ==
    /\ revision < MaxRevision
    /\ deps' = new
    /\ revision' = revision + 1
    /\ published' = IF Policy = "noInvalidate" THEN published ELSE -1
    /\ invalidated' = (invalidated \/ (published # -1 /\ Policy # "noInvalidate"))
    /\ UNCHANGED <<target, sample>>

Change ==
    \/ ~deps.moved /\ Edit([deps EXCEPT !.moved = TRUE])
    \/ deps.moved /\ ~deps.rspLeft /\ Edit([deps EXCEPT !.rspLeft = TRUE])
    \/ ~deps.sealed /\ Edit([deps EXCEPT !.sealed = TRUE])
    \/ deps.borrower /\ Edit([deps EXCEPT !.borrower = FALSE])
    \/ ~deps.borrower /\ ~deps.sealed /\ Edit([deps EXCEPT !.borrower = TRUE])
    \/ Edit([deps EXCEPT !.alias = ~@])

Observe ==
    /\ sample' = [rev |-> revision, clear |-> ObservedClear,
                   sealed |-> deps.sealed]
    /\ UNCHANGED <<target, deps, revision, published, invalidated>>

Publish ==
    /\ published = -1
    /\ sample.rev # -1
    /\ sample.clear /\ sample.sealed
    /\ (Policy = "cached" \/ sample.rev = revision)
    /\ published' = sample.rev
    /\ UNCHANGED <<target, deps, revision, sample, invalidated>>

Next == Change \/ Observe \/ Publish \/ UNCHANGED vars
Spec == Init /\ [][Next]_vars

\* A live review token must describe the current sealed, dependency-free
\* stack candidate. A containing descriptor includes a still-live root.
ReviewSound ==
    published = -1 \/ (published = revision /\ deps.sealed /\ ActualClear)

\* Negated witnesses establish non-vacuity; the checker must find a trace.
NoPublishWitness == published = -1
NoInvalidationWitness == ~invalidated
=============================================================================
