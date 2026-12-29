-------------------------- MODULE ReleaseProgress --------------------------
EXTENDS SectionRelease

\* Post-close experiment. B never retires. Only A can make local progress.
\* The inherited shared variable is ground truth, not a cached observation.
CONSTANTS Policy, MaxEdits
ASSUME MaxEdits \in 0..2
ASSUME Policy \in {"checked", "cached", "oneBit", "noFence", "whole"}

VARIABLES revision, sampled, sawShared
evidence == <<revision, sampled, sawShared>>
state == <<vars, evidence>>

Start ==
    /\ shared \in BOOLEAN
    /\ known = FALSE
    /\ closed = TRUE
    /\ cpu = Parts
    /\ cancelled = {"B"}
    /\ device = Parts
    /\ copies = Parts
    /\ invalidated = {}
    /\ receipts = {}
    /\ reused = {}
    /\ revision = 0
    /\ sampled = 0
    /\ sawShared = FALSE

\* At most two changes, including edits preserving the coupling bit.
\* A post-handoff fence prevents old work from expanding into the new owner.
Edit ==
    /\ revision < MaxEdits
    /\ (reused = {} \/ Policy = "noFence")
    /\ revision' = revision + 1
    /\ shared' \in BOOLEAN
    /\ UNCHANGED <<known, closed, cpu, cancelled, device, copies,
                   invalidated, receipts, reused, sampled, sawShared>>

Observe ==
    /\ ~known \/ sampled # revision
    /\ known' = TRUE
    /\ sampled' = revision
    /\ sawShared' = shared
    /\ UNCHANGED <<revision, shared, closed, cpu, cancelled, device,
                   copies, invalidated, receipts, reused>>

Current ==
    CASE Policy = "cached" -> TRUE
      [] Policy = "oneBit" -> sampled % 2 = revision % 2
      [] OTHER -> sampled = revision

\* Compare and publish atomically. This is a new candidate guard, not a
\* claim that the fixed-topology Reuse action handles edits.
Publish ==
    /\ closed /\ "A" \notin reused /\ Drained("A")
    /\ IF Policy = "whole" THEN Drained("B")
       ELSE known /\ Current /\ ~sawShared
    /\ reused' = {"A"}
    /\ UNCHANGED <<shared, known, closed, cpu, cancelled, device,
                   copies, invalidated, receipts, evidence>>

DrainA ==
    /\ (DropCPU("A") \/ Retire("A") \/ FinishCopy("A") \/ Acknowledge("A", 1))
    /\ UNCHANGED evidence

Step ==
    \/ Edit
    \/ Observe
    \/ DrainA
    \/ Publish
    \/ UNCHANGED state

\* DrainA is monotone with four possible events. No fairness for B or edits.
WithoutObservationFairness ==
    /\ Start /\ [][Step]_state
    /\ WF_state(DrainA)
    /\ WF_state(Publish)

Spec == WithoutObservationFairness /\ WF_state(Observe)

ProgressType ==
    /\ TypeOK
    /\ revision \in 0..MaxEdits /\ sampled \in 0..revision
    /\ sawShared \in BOOLEAN
    /\ "B" \in device /\ "B" \notin reused

\* Stabilization refers to actual separation, not the guard being enabled.
IndependentProgress == (<>[](~shared)) => <>("A" \in reused)
=============================================================================
