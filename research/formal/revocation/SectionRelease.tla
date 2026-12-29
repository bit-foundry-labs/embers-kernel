-------------------------- MODULE SectionRelease --------------------------
EXTENDS Naturals

\* One revocation of a pair of distinct backing extents, initially occupied.
\* A shared command path can reach both. Unknown topology is conservative.
CONSTANT Fault
ASSUME Fault \in {"none", "localOnly", "cancelIsDrain", "skipCopy", "staleAck"}

Parts == {"A", "B"}
VARIABLES shared, known, closed, cpu, cancelled, device, copies,
          invalidated, receipts, reused
vars == <<shared, known, closed, cpu, cancelled, device, copies,
          invalidated, receipts, reused>>

\* shared is ground truth for the safety oracle. The guard learns it only
\* through the trusted observation in Required, never from an empty queue.
Init ==
    /\ shared \in BOOLEAN
    /\ known = FALSE
    /\ closed = FALSE
    /\ cpu = Parts
    /\ cancelled = {}
    /\ device = Parts
    /\ copies = Parts
    /\ invalidated = {}
    /\ receipts = {}
    /\ reused = {}

Close ==
    /\ ~closed
    /\ closed' = TRUE
    /\ UNCHANGED <<shared, known, cpu, cancelled, device, copies,
                   invalidated, receipts, reused>>

ObserveTopology ==
    /\ ~known
    /\ known' = TRUE
    /\ UNCHANGED <<shared, closed, cpu, cancelled, device, copies,
                   invalidated, receipts, reused>>

DropCPU(p) ==
    /\ p \in cpu
    /\ cpu' = cpu \ {p}
    /\ UNCHANGED <<shared, known, closed, cancelled, device, copies,
                   invalidated, receipts, reused>>

RequestCancel(p) ==
    /\ closed /\ p \in device /\ p \notin cancelled
    /\ cancelled' = cancelled \cup {p}
    /\ UNCHANGED <<shared, known, closed, cpu, device, copies,
                   invalidated, receipts, reused>>

\* Retirement of this command is stronger than a cancellation request.
\* The software continuation is reserved from admission to avoid a gap.
Retire(p) ==
    /\ p \in device
    /\ device' = device \ {p}
    /\ UNCHANGED <<shared, known, closed, cpu, cancelled, copies,
                   invalidated, receipts, reused>>

FinishCopy(p) ==
    /\ p \notin device /\ p \in copies
    /\ copies' = copies \ {p}
    /\ UNCHANGED <<shared, known, closed, cpu, cancelled, device,
                   invalidated, receipts, reused>>

\* Epoch 0 is stale. Epoch 1 certifies only translation invalidation.
\* Neither says anything about command or copyback retirement.
Acknowledge(p, epoch) ==
    /\ closed /\ <<p, epoch>> \notin receipts
    /\ receipts' = receipts \cup {<<p, epoch>>}
    /\ invalidated' = IF epoch = 1 THEN invalidated \cup {p} ELSE invalidated
    /\ UNCHANGED <<shared, known, closed, cpu, cancelled, device, copies, reused>>

Required(p) ==
    IF Fault = "localOnly" \/ (known /\ ~shared) THEN {p} ELSE Parts

Drained(q) ==
    /\ q \notin cpu
    /\ (<<q, 1>> \in receipts \/
        (Fault = "staleAck" /\ <<q, 0>> \in receipts))
    /\ ((q \notin device /\ (q \notin copies \/ Fault = "skipCopy")) \/
        (Fault = "cancelIsDrain" /\ q \in cancelled))

Reuse(p) ==
    /\ closed /\ p \notin reused
    /\ \A q \in Required(p) : Drained(q)
    /\ reused' = reused \cup {p}
    /\ UNCHANGED <<shared, known, closed, cpu, cancelled, device, copies,
                   invalidated, receipts>>

Next ==
    \/ (reused = Parts /\ UNCHANGED vars)
    \/ Close
    \/ ObserveTopology
    \/ \E p \in Parts :
        \/ DropCPU(p)
        \/ RequestCancel(p)
        \/ Retire(p)
        \/ FinishCopy(p)
        \/ \E epoch \in 0..1 : Acknowledge(p, epoch)
        \/ Reuse(p)

TypeOK ==
    /\ shared \in BOOLEAN /\ known \in BOOLEAN /\ closed \in BOOLEAN
    /\ cpu \subseteq Parts /\ cancelled \subseteq Parts
    /\ device \subseteq copies /\ copies \subseteq Parts
    /\ invalidated \subseteq Parts /\ receipts \subseteq (Parts \X (0..1))
    /\ reused \subseteq Parts

\* Inspect outstanding effects directly, without calling either guard.
NoOldEffect ==
    \A p \in reused :
        /\ closed
        /\ \A q \in Parts :
            (shared \/ p = q) =>
                (q \notin (cpu \cup device \cup copies) /\ q \in invalidated)

\* Deliberately false reachability checks, enabled only in witness runs.
NoPartialWitness ==
    ~("A" \in reused /\ "B" \in device /\ "B" \in cancelled /\ ~shared)

NoSharedWitness ==
    ~(shared /\ reused = Parts)
=============================================================================
