//! Black-box checks on dispatch events, independent of the simulator's wait counters.
use scheduler_baseline::budget::{observe_budgeted, BudgetJob};
use scheduler_baseline::Job;
use std::num::NonZeroU32;

fn job(id: u32, arrival: u32, budget: u32) -> BudgetJob {
    BudgetJob {
        job: Job {
            id,
            arrival,
            work: 1000,
        },
        budget,
    }
}

// No blocking or replenishment. Stop counting when the target consumes its
// last eligible tick. Include an unfinished trailing wait at the horizon.
fn peak_wait(target: BudgetJob, trace: &[(u32, u32)], horizon: u32) -> u32 {
    let mut left = target.job.work.min(target.budget);
    let mut gap = 0;
    let mut peak = 0;
    for tick in target.job.arrival..horizon {
        if left == 0 {
            break;
        }
        if trace.contains(&(tick, target.job.id)) {
            left -= 1;
            gap = 0;
        } else {
            gap += 1;
            peak = peak.max(gap);
        }
    }
    peak
}

#[test]
fn bound_is_reached_and_the_next_tick_serves_the_target() {
    for n in 1..=16 {
        for k in 1..=8 {
            let bound = (n - 1) * (k + 1);
            let jobs: Vec<_> = (1..=n).map(|id| job(id, 0, 1000)).collect();
            let mut hints = vec![Some(1); bound as usize + 1];
            hints[0] = None;
            let run = observe_budgeted(&jobs, &hints, bound + 1, NonZeroU32::new(k)).unwrap();
            let trace = &run.report.dispatches;
            let target = *jobs.last().unwrap();
            assert_eq!(peak_wait(target, trace, bound), bound);
            assert_eq!(trace.last(), Some(&(bound, n)));
        }
    }
}

#[test]
fn later_arrivals_and_exhaustion_respect_peak_runnable_count() {
    // Job 1 spends its only tick before job 3 arrives. At most two jobs
    // are runnable together even though four jobs appear in the input.
    let jobs = [job(1, 0, 1), job(2, 1, 9), job(3, 2, 2), job(4, 1, 0)];
    let choices = [None, Some(1), Some(2), Some(3), Some(99)];
    for mut pattern in 0..choices.len().pow(7) {
        let mut hints = [None; 7];
        for hint in &mut hints {
            *hint = choices[pattern % choices.len()];
            pattern /= choices.len();
        }
        let run = observe_budgeted(&jobs, &hints, 7, NonZeroU32::new(2)).unwrap();
        for target in jobs {
            let wait = peak_wait(target, &run.report.dispatches, 7);
            assert!(wait <= 3, "target={target:?} hints={hints:?} wait={wait}");
        }
    }
}

#[test]
fn weakened_policies_violate_the_two_recommendation_contract() {
    let jobs = [job(1, 0, 10), job(2, 0, 10), job(3, 0, 10)];
    let mut hints = [Some(1); 9];
    hints[0] = None;
    // Negative controls use the real dispatcher with a one-tick-late
    // override and with no override. Keep the intended K=2 bound fixed.
    for (limit, expected) in [(Some(2), 6), (Some(3), 8), (None, 9)] {
        let policy = limit.and_then(NonZeroU32::new);
        let run = observe_budgeted(&jobs, &hints, 9, policy).unwrap();
        let wait = peak_wait(jobs[2], &run.report.dispatches, 9);
        assert_eq!(wait, expected);
        assert_eq!(wait > 6, limit != Some(2));
    }
}
