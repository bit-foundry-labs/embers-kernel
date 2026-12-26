//! Independent small-state reference oracle for dispatch/completion semantics.
//! Uses a plain indexed ready list, not the production VecDeque or its metrics.
use scheduler_baseline::{simulate, Completion, Error, Job, Policy};

fn reference(jobs: &[Job], horizon: u32, policy: Policy) -> Result<Vec<Completion>, Error> {
    let mut remaining: Vec<u32> = jobs.iter().map(|job| job.work).collect();
    let mut first_run = vec![None; jobs.len()];
    let mut ready: Vec<usize> = Vec::new();
    let mut result = Vec::new();

    for tick in 0..horizon {
        for (index, job) in jobs.iter().enumerate() {
            if job.arrival == tick {
                ready.push(index);
            }
        }
        if !ready.is_empty() {
            let index = ready.remove(0);
            if first_run[index].is_none() {
                first_run[index] = Some(tick);
            }
            remaining[index] -= 1;
            if remaining[index] == 0 {
                let start = first_run[index].expect("completed job must have run");
                result.push(Completion {
                    id: jobs[index].id,
                    first_run: start,
                    finished: tick + 1,
                    response: start - jobs[index].arrival,
                    turnaround: tick + 1 - jobs[index].arrival,
                });
            } else if policy == Policy::FirstComeFirstServed {
                ready.insert(0, index);
            } else {
                ready.push(index);
            }
        }
        if result.len() == jobs.len() {
            return Ok(result);
        }
    }
    if jobs.is_empty() {
        Ok(result)
    } else {
        Err(Error::HorizonExceeded)
    }
}

#[test]
fn exhaustive_three_job_oracle_including_truncated_horizons() {
    // 3 jobs × 3 arrival ticks × 3 work sizes, all ordered combinations.
    // Check both policies at every horizon from 0 through 12.
    let mut checked = 0u32;
    for a in 0..9 {
        for b in 0..9 {
            for c in 0..9 {
                let jobs = [a, b, c].map(|case| Job {
                    id: 0, // overwritten with distinct IDs below
                    arrival: case / 3,
                    work: case % 3 + 1,
                });
                let jobs = [
                    Job { id: 1, ..jobs[0] },
                    Job { id: 2, ..jobs[1] },
                    Job { id: 3, ..jobs[2] },
                ];
                for policy in [Policy::RoundRobin, Policy::FirstComeFirstServed] {
                    for horizon in 0..=12 {
                        assert_eq!(
                            simulate(&jobs, horizon, policy),
                            reference(&jobs, horizon, policy),
                            "jobs={jobs:?}, policy={policy:?}, horizon={horizon}"
                        );
                        checked += 1;
                    }
                }
            }
        }
    }
    assert_eq!(checked, 18_954);
}

#[test]
fn oracle_covers_idle_arrivals_and_exact_completion_boundary() {
    let jobs = [
        Job {
            id: 9,
            arrival: 5,
            work: 2,
        },
        Job {
            id: 4,
            arrival: 5,
            work: 1,
        },
    ];
    for policy in [Policy::RoundRobin, Policy::FirstComeFirstServed] {
        for horizon in 0..=10 {
            assert_eq!(
                simulate(&jobs, horizon, policy),
                reference(&jobs, horizon, policy),
                "policy={policy:?}, horizon={horizon}"
            );
        }
    }
}
