---------------------------- MODULE DarhConcurrent ----------------------------
EXTENDS Integers
CONSTANT Policy
ASSUME Policy \in {"checked", "wrapped", "lateAdmission", "ignoreSecond"}

Borrowers == {0, 1}
MaxGeneration == 2
Modes == {"idle", "pending", "active"}
Idle == [mode |-> "idle", stamp |-> -1]
VARIABLES phase, generation, handles
vars == <<phase, generation, handles>>

TypeOK ==
    /\ phase \in {"open", "closed", "review"}
    /\ generation \in 0..MaxGeneration
    /\ handles \in [Borrowers -> [mode : Modes, stamp : (-1)..MaxGeneration]]
    /\ \A b \in Borrowers :
           (handles[b].mode = "idle") <=> (handles[b].stamp = -1)

Init ==
    /\ phase = "open"
    /\ generation = 0
    /\ handles = [b \in Borrowers |-> Idle]

SetHandle(b, value) ==
    /\ handles' = [handles EXCEPT ![b] = value]
    /\ UNCHANGED <<phase, generation>>

Sample(b) ==
    /\ phase = "open"
    /\ handles[b].mode = "idle"
    /\ SetHandle(b, [mode |-> "pending", stamp |-> generation])

Fresh(b) ==
    IF Policy = "wrapped"
    THEN handles[b].stamp % 2 = generation % 2
    ELSE handles[b].stamp = generation

Activate(b) ==
    /\ (phase = "open" \/ Policy = "lateAdmission")
    /\ handles[b].mode = "pending"
    /\ Fresh(b)
    /\ SetHandle(b, [mode |-> "active", stamp |-> handles[b].stamp])

Cancel(b) ==
    /\ handles[b].mode = "pending"
    /\ SetHandle(b, Idle)

Release(b) ==
    /\ handles[b].mode = "active"
    /\ SetHandle(b, Idle)

Close ==
    /\ phase = "open"
    /\ phase' = "closed"
    /\ UNCHANGED <<generation, handles>>

Drained ==
    IF Policy = "ignoreSecond"
    THEN handles[0].mode # "active"
    ELSE \A b \in Borrowers : handles[b].mode # "active"

Publish ==
    /\ phase = "closed"
    /\ Drained
    /\ phase' = "review"
    /\ UNCHANGED <<generation, handles>>

Reopen ==
    /\ phase = "review"
    /\ generation < MaxGeneration
    /\ generation' = generation + 1
    /\ phase' = "open"
    /\ UNCHANGED handles

Next ==
    \/ \E b \in Borrowers : Sample(b) \/ Activate(b) \/ Cancel(b) \/ Release(b)
    \/ Close
    \/ Publish
    \/ Reopen
    \/ UNCHANGED vars

Spec == Init /\ [][Next]_vars

BorrowerSound ==
    /\ \A b \in Borrowers : handles[b].mode = "active" => handles[b].stamp = generation
    /\ phase = "review" => (\A b \in Borrowers : handles[b].mode # "active")

NoReviewWitness == phase # "review"
NoDualActiveWitness == \E b \in Borrowers : handles[b].mode # "active"
NoABAWitness ==
    ~(generation = 2 /\ (\E b \in Borrowers :
       handles[b].mode = "pending" /\ handles[b].stamp = 0))
=============================================================================
