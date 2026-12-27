-------------------------- MODULE DarhIntegrated --------------------------
EXTENDS Integers
CONSTANT Policy
ASSUME Policy \in {"checked","cached","noInvalidate","omitRoot","ignoreSecond","wrapped","lateAdmission"}
B == {0,1}
MaxRevision == 7
MaxGeneration == 2
VARIABLES target, layout, alias, opened, gen, handles, rev, sample, published, late
vars == <<target, layout, alias, opened, gen, handles, rev, sample, published, late>>
Active(h) == h >= 3
TypeOK ==
    /\ target \in {"stack","descriptor"}
    /\ layout \in 0..2
    /\ alias \in BOOLEAN
    /\ opened \in BOOLEAN
    /\ gen \in 0..MaxGeneration
    /\ handles \in [B -> (-1)..5]
    /\ rev \in 0..MaxRevision
    /\ sample \in [rev : (-1)..MaxRevision, clear : BOOLEAN]
    /\ published \in (-1)..MaxRevision
    /\ late \in BOOLEAN

Init ==
    /\ target \in {"stack","descriptor"}
    /\ layout = 0
    /\ alias = FALSE
    /\ opened = TRUE
    /\ gen = 0
    /\ handles = [b \in B |-> -1]
    /\ rev = 0
    /\ sample = [rev |-> -1, clear |-> FALSE]
    /\ published = -1
    /\ late = FALSE

Candidate == IF target = "stack" THEN 0..15 ELSE 0..106
LiveFrames ==
    (IF layout = 0 THEN {0} ELSE {})
    \cup (IF layout < 2 THEN {1} ELSE {})
    \cup (IF alias THEN {0} ELSE {})
ActualUsed == LiveFrames \cup {20} \cup {2+b : b \in {j \in B : Active(handles[j])}}
ObservedUsed ==
    LiveFrames \cup (IF Policy = "omitRoot" THEN {128} ELSE {20})
    \cup {2+b : b \in {j \in B : Active(handles[j]) /\ (Policy # "ignoreSecond" \/ j = 0)}}
ActualClear == ~opened /\ Candidate \cap ActualUsed = {}
ObservedClear == ~opened /\ Candidate \cap ObservedUsed = {}

Edit(l,a,o,g,h,lateFlag) ==
    /\ rev < MaxRevision
    /\ layout' = l
    /\ alias' = a
    /\ opened' = o
    /\ gen' = g
    /\ handles' = h
    /\ late' = lateFlag
    /\ rev' = rev + 1
    /\ published' = IF Policy = "noInvalidate" THEN published ELSE -1
    /\ UNCHANGED <<target,sample>>

Observe ==
    /\ sample' = [rev |-> rev, clear |-> ObservedClear]
    /\ UNCHANGED <<target,layout,alias,opened,gen,handles,rev,published,late>>
Publish ==
    /\ published = -1
    /\ sample.clear
    /\ (Policy = "cached" \/ sample.rev = rev)
    /\ published' = sample.rev
    /\ UNCHANGED <<target,layout,alias,opened,gen,handles,rev,sample,late>>

SampleHandle(b) ==
    /\ opened /\ handles[b] = -1
    /\ handles' = [handles EXCEPT ![b] = gen]
    /\ UNCHANGED <<target,layout,alias,opened,gen,rev,sample,published,late>>
Cancel(b) ==
    /\ handles[b] \in 0..2
    /\ handles' = [handles EXCEPT ![b] = -1]
    /\ UNCHANGED <<target,layout,alias,opened,gen,rev,sample,published,late>>
Activate(b) ==
    /\ handles[b] \in 0..2
    /\ (opened \/ Policy = "lateAdmission")
    /\ (IF Policy = "wrapped" THEN handles[b] % 2 = gen % 2 ELSE handles[b] = gen)
    /\ Edit(layout,alias,opened,gen,[handles EXCEPT ![b] = @+3],late \/ ~opened)
Release(b) ==
    /\ Active(handles[b])
    /\ Edit(layout,alias,opened,gen,[handles EXCEPT ![b] = -1],late)
Change ==
    \/ layout < 2 /\ Edit(layout+1,alias,opened,gen,handles,late)
    \/ Edit(layout,~alias,opened,gen,handles,late)
    \/ opened /\ Edit(layout,alias,FALSE,gen,handles,late)
    \/ ~opened /\ gen < MaxGeneration /\ (\A b \in B : ~Active(handles[b]))
       /\ Edit(layout,alias,TRUE,gen+1,handles,late)
Next ==
    \/ Observe
    \/ Publish
    \/ Change
    \/ \E b \in B : SampleHandle(b) \/ Cancel(b) \/ Activate(b) \/ Release(b)
    \/ UNCHANGED vars
Spec == Init /\ [][Next]_vars
IntegratedSound ==
    /\ ~late
    /\ \A b \in B : Active(handles[b]) => handles[b]-3 = gen
    /\ published = -1 \/ (published = rev /\ ActualClear)

NoReviewWitness == published = -1
NoDualActiveWitness == \E b \in B : ~Active(handles[b])
NoABAWitness == ~(gen = 2 /\ (\E b \in B : handles[b] = 0))
=============================================================================
