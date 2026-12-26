# Deterministic scheduler baseline

This host-only Rust experiment models one CPU with one-tick round-robin dispatch and a non-preemptive first-come-first-served comparison. It is an independent starting point for issue #4; it does not implement a kernel scheduler, hardware timing, enforcement, or AI policy. The existing policy-guard experiment models admission, not execution, and is not connected here.

At each tick, jobs arriving at that tick enter the queue in input order. One queued job runs for one tick and rejoins the tail if incomplete. A job arriving at the next tick follows jobs already in the queue. Under first-come-first-served, the active job remains at the front until completion; equal-arrival jobs retain input order. Completion is measured at the end of a tick; response is first-run time minus arrival, and turnaround is finish time minus arrival. Idle ticks advance time. Empty jobs, duplicate IDs, more than 1,024 jobs, and runs that do not finish within the caller's horizon are rejected. No partial measurements are returned on a horizon failure.

```sh
cargo test --offline --manifest-path experiments/scheduler-baseline/Cargo.toml
cargo run --offline --manifest-path experiments/scheduler-baseline/Cargo.toml
cargo clippy --offline --all-targets --manifest-path experiments/scheduler-baseline/Cargo.toml -- -D warnings
```

The example includes two initial bursts and a later arrival. Units are simulated ticks, not milliseconds or performance measurements. This initial model does not measure context switching overhead, I/O blocking, deadlines, budgets, starvation over unbounded workloads, multicore contention, energy, or p99 latency. The examples compare two policies on three hand-authored traces. This is insufficient to establish which policy performs better generally. Future experiments should add representative, reproducible traces and aggregate measurements.

The executable runs three fixed traces: interactive bursts alongside a long job, simultaneous arrivals, and staggered background jobs. It reports each job's response and turnaround in simulated ticks plus the maximum of each per trace and policy. Maximum response is the longest wait for the first CPU tick, not the longest gap between subsequent ticks. These deliberately small synthetic examples are not representative performance benchmarks.

The separate `budget` module models a finite lifetime CPU allowance per job. Once exhausted, the job stops with its unfinished work reported; budgets never replenish. Each tick may carry a pre-supplied job-ID recommendation. A missing or invalid recommendation falls back to the round-robin queue; a recommendation can select only a currently runnable, budgeted job. This is a sequential host model with a trusted simulator and supplied recommendations, not an authenticated capability, real scheduler, actual policy process, timed deadline, or live failure recovery. In particular, valid recommendations can repeatedly favor one job, so no fairness or starvation guarantee is claimed. The caller supplies a finite horizon; incomplete runs return an error.

The optional `simulate_budgeted_with_limit` experiment allows at most a nonzero number of consecutive accepted recommendations before selecting the front of the round-robin queue. Any queue selection or an idle tick resets the count; the default `simulate_budgeted` remains unchanged. The limit counts all accepted recommendations, even when recommendations alternate between jobs. Both paths respect finite job budgets. `forced_fallback_dispatches` counts queue selections caused by this limit, including selections when only one job is runnable.

The executable also prints a small repeated-suggestion comparison. For each job, `first_wait` counts ticks from arrival until first dispatch; `longest_wait` is the maximum of that first wait and the number of non-running ticks between its consecutive dispatches. This example has enough budget for every job to finish. It does not measure post-exhaustion waiting or model jobs that block. These trace-specific figures are simulated ticks, not wall-clock measurements, a general fairness bound, or a guarantee for a real scheduler.

## Research-to-experiment map

Sources distinguish background, tested systems, and recommendations; none of their measurements transfers to this simulator.

| Primary source | Connection to this experiment | Evidence still needed |
| --- | --- | --- |
| Arpaci-Dusseau and Arpaci-Dusseau, *Operating Systems: Three Easy Pieces*, [Scheduling: Introduction](https://pages.cs.wisc.edu/~remzi/OSFEP/cpu-sched.pdf), ch. 7; [Multi-Level Feedback Queue](https://pages.cs.wisc.edu/~remzi/OSFEP/cpu-sched-mlfq.pdf), ch. 8. University textbook. | The existing FCFS/RR examples expose response versus completion tradeoffs; feedback-based scheduling motivates another baseline, not automatic adoption. | Add blocking/wakeup and overhead semantics before comparing a feedback policy. Do not assume all task durations are known. |
| Lyons et al., [Scheduling-Context Capabilities](https://trustworthy.systems/publications/full_text/Lyons_MAH_18.pdf), EuroSys 2018. Peer-reviewed paper. | Distinguishes rights to CPU time and resource accounting; compare its scheduling-context and replenishment semantics with this model's lifetime tick allowances. | Model periodic replenishment and admission assumptions separately; this simulator has no protected capabilities or temporal-isolation guarantee. |
| Humphries et al., [ghOSt](https://research.google/pubs/ghost-fast-and-flexible-user-space-delegation-of-linux-scheduling/), SOSP 2021; Linux [sched_ext](https://docs.kernel.org/scheduler/sched-ext.html). Peer-reviewed paper and maintainer documentation. | Motivates studying replaceable policies and failure fallback. `simulate_budgeted_with_limit` exercises one deterministic override. | Pre-supplied hints are not a running policy process. Add explicit late, absent, stale, invalid, and failed-policy scenarios before claiming recovery. Linux's BPF-based design is a comparison, not Embers architecture. |
| Xiao et al., [MUSched](https://www.usenix.org/conference/osdi26/presentation/xiao), OSDI 2026. Peer-reviewed operational-systems paper. | Highlights interaction-critical tasks and cross-process dependencies as questions for realistic workloads. | The current one-CPU simulation has no IPC dependency, multicore scheduling, real-time latency, or mobile-device validation. Do not transfer the paper's measurements. |

### Next bounded question

For a continuously runnable job with positive remaining budget, how many simulated ticks can pass before its next dispatch if recommendations are adversarial? State the number of runnable jobs, arrival order, recommendation limit, admission and queue rules, and the measurement horizon. Compare unlimited suggestions, the limited fallback, and a no-suggestion round-robin baseline using identical traces. Establish a candidate bound and seek counterexamples before asserting it; finite tests alone are not a general proof.

`observe_budgeted` preserves incomplete traces while the existing completed-run APIs continue to return `HorizonExceeded`. Its exclusive `observed_until` is the end of the last processed tick, or zero if no tick was processed; a fully resolved workload may stop before the requested horizon. A job arriving at the horizon has not arrived within the observed window. Per job, `first_wait` is absent until the first dispatch; `longest_wait` includes first wait, gaps between runs and any unfinished trailing wait at `observed_until`; `waiting_at_end` is present only if the job remains runnable. Not-yet-arrived and zero-budget jobs have no runnable wait. Completed and exhausted jobs accrue no further wait. All values are integer simulated ticks; blocked tasks and budget replenishment are not modeled.

The executable's four-tick partial example compares the same workload under the three policies. Its `None` first wait means the job has not run yet; it does not establish that it would never run. An incomplete trace, a completed trace, and an error remain distinct outcomes. No inference about wall-clock latency, unbounded starvation or real-kernel fairness follows from these examples.

### Tight waiting bound for this queue model

Let N ≥ 1 bound the number of runnable jobs **after admission and before each dispatch**, including the target. Let K ≥ 1 be the maximum number of consecutive accepted recommendations. A continuously runnable target with positive work and budget waits at most **(N − 1)(K + 1) ticks** before service. Count missed dispatches from arrival or immediately after a run. The dispatch tick itself is excluded. A shorter observation can end before service.

**Argument.** While the target waits, the CPU cannot idle. At least one selection in each K + 1 consecutive ticks uses the front of the queue. A missing or invalid hint can only bring that selection forward. A job ahead of the target that runs either leaves or rejoins behind it. New arrivals join behind it too. Thus with A jobs ahead, service occurs within (A + 1)(K + 1) dispatches, counting the service tick. This also holds with a partially used recommendation allowance.

- If A ≤ N − 2, subtract the service tick to obtain a wait of at most (N − 1)(K + 1) − 1.
- If A = N − 1, nobody is behind the target. The first dispatch must either serve it or remove a job ahead. In the latter case add that first missed tick to the preceding bound. With N = 1 the target runs immediately.

**Attainment.** Start N sufficiently funded jobs in order, let the queue pick job 1 first, then always suggest job 1. Each subsequent queue selection advances one position every K + 1 ticks. For N = 3 and K = 2 the dispatches are `1, 1, 1, 2, 1, 1, 3`. The third job waits six ticks. The older N(K + 1) − 1 estimate allowed delaying the first advance even when all other jobs were ahead.

This is a mathematical argument about the stated rules. The Rust implementation has no machine-checked proof. The bound does not cover blocking, replenishment, multiple CPUs, elapsed hardware time or live policy failures. Use wide arithmetic for large bounds, which may exceed a u32 observation horizon.

[Dispatch tests](tests/wait_bound.rs) check exact attainment for 128 (N, K) pairs and independently count waits for 78,125 seven-tick hint traces with staggered arrivals, exhaustion and a zero-budget job. Negative controls deliberately relax the K = 2 contract to K = 3 and to unlimited hints on identical inputs. Both must exceed six ticks.

The test `staggered_arrivals_and_adversarial_hints_stay_within_candidate_wait` checks all 15,625 six-choice recommendation patterns, repeated over nine ticks, for three specific arrival orders and each of limits one and two: 93,750 finite runs. Its choices include missing and invalid recommendations. Every simulated job has sufficient work and budget throughout the observation. The companion unlimited-suggestion case reaches nine waiting ticks, exceeding the candidate threshold of six for `N = 3` and `K = 2`. Neither result establishes the candidate for all inputs or proves unbounded starvation. The queue argument above supplies the reasoning beyond those examples.

The `wait_accounting_matches_independent_tick_recount` test checks the observation metrics with a separate tick-by-tick recount across 112,500 finite runs. It varies three workloads, four horizons, unlimited and two limited policies, and every five-tick pattern of five hint choices. The recount uses the simulator's own dispatch and terminal events as input: it can reveal wait-accounting discrepancies, but does not independently validate that those scheduling events are correct or prove the waiting threshold.

### Bounded completion and dispatch comparisons

`tests/dispatch_oracle.rs` compares ordered completions and the horizon error
on 729 three-job workloads, two policies and 13 horizons (18,954 cases).
The indexed-list reference shares the simulator's tick ordering. Both can
agree on an incorrect rule. A separate fixture covers late arrivals.

For `observe_budgeted`, the reference ranks eligible jobs by valid hint,
readiness time and input position. It uses no queue. IDs 9, 4, 7 make
input order different from ID order. Each workload runs with all 64
three-tick hint patterns drawn from those IDs and no hint. After tick two
the scheduler falls back to the queue. Compare every dispatch in 46,656
runs. All jobs have full funding, no suggestion limit and a 12-tick
horizon. This comparison does not cover partial budgets or forced fallback.

Run `cargo test --offline --manifest-path experiments/scheduler-baseline/Cargo.toml --test dispatch_oracle`.
