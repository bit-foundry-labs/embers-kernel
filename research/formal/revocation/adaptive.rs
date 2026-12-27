//! Compare eight consecutive recoveries under a single budget.
//! The scheduler sees its own past charges. Only the synthetic signal
//! generator and the environment know the current cheap route.

use super::{choose, Evidence, Grant, Hint, Service};

#[derive(Clone, Copy)]
enum Rule {
    Value { errors: u8, fee: u8, assumed: u8 },
    Fixed,
    Adaptive,
    Assisted { errors: u8, fee: u8 },
    Reserved { errors: u8, fee: u8 },
}

#[derive(Default)]
struct Memory {
    last: u8,
    flipped: bool,
    surprised: bool,
    samples: u8,
    hits: u8,
}

impl Memory {
    fn predict(&self) -> u8 {
        self.last ^ u8::from(self.flipped)
    }

    fn observe(&mut self, route: u8, work: u8) {
        // With exactly two routes and known prices, a miss reveals the other.
        let cheap = route ^ u8::from(work == 5);
        self.hits += u8::from(self.predict() == cheap);
        let changed = cheap != self.last;
        self.surprised = self.samples >= 2 && changed != self.flipped;
        self.flipped = self.samples > 0 && changed;
        self.last = cheap;
        self.samples += 1;
    }
}

// Keep one unit for every remaining recovery. If a four-unit miss
// still fits, do not spend that last buffer on a consultation. Once
// the buffer is gone, an affordable hint may help avoid another miss.
fn affordable(balance: u8, steps: u8, fee: u8) -> bool {
    let Some(slack) = balance.checked_sub(steps) else {
        return false;
    };
    slack >= fee && (slack < 4 || slack - fee >= 4)
}

// Estimate completion before requesting the current hint. The local rate
// adds one hit and one miss, rounded to tenths. Freeze both rates and
// assume independent outcomes within this forecast only. Replan after
// each observed charge. The assumed hint rate is an input, never measured
// from the error mask. These are synthetic probabilities, not guarantees.
fn consult(memory: &Memory, balance: u8, steps: u8, fee: u8, assumed: u8) -> bool {
    assert!((1..=8).contains(&steps) && assumed <= 10);
    let Some(slack) = balance.checked_sub(steps) else {
        return false;
    };
    if slack < fee || slack >= 4 * steps {
        return false;
    }
    let samples = memory.samples + 2;
    let local = (10 * (memory.hits + 1) + samples / 2) / samples;

    // Reserve one unit per step. A miss consumes four more. Each row
    // scales completion by 10^n (at most 10^8). Descending slack keeps
    // all needed entries from the previous row intact. Ties stay local.
    let mut best = [1u32; 32];
    for n in 1..=steps {
        for s in (0..=slack).rev() {
            let score = |rate: u8, cost: u8| {
                let Some(left) = s.checked_sub(cost) else {
                    return 0;
                };
                let miss = left.checked_sub(4).map_or(0, |i| best[usize::from(i)]);
                u32::from(rate) * best[usize::from(left)] + u32::from(10 - rate) * miss
            };
            let skip = score(local, 0);
            let buy = score(assumed, fee);
            if n == steps {
                return buy > skip;
            }
            best[usize::from(s)] = skip.max(buy);
        }
    }
    unreachable!()
}

fn complete(history: u8, rule: Rule, budget: u8) -> bool {
    replay(history, rule, budget).0
}

// Return completion and the epoch mask of requested hints, including
// a request followed by a work charge that exhausts the budget.
fn replay(history: u8, rule: Rule, budget: u8) -> (bool, u8) {
    let (done, mask, _) = measured(history, rule, budget);
    (done, mask)
}

fn measured(history: u8, rule: Rule, mut budget: u8) -> (bool, u8, u8) {
    let mut paid = 0;
    let mut requests = 0;
    let mut service = Service::default();
    let mut memory = Memory::default();
    for t in 0..8 {
        service.fail();
        let epoch = service.epoch;
        let proof = Evidence { epoch, eligible: 3 };
        let request = match rule {
            Rule::Value { errors, fee, assumed } if consult(&memory, budget, 8 - t, fee, assumed) => {
                Some((errors, fee))
            }
            Rule::Assisted { errors, fee } | Rule::Reserved { errors, fee }
                if (t < 2 || memory.surprised)
                    && (matches!(rule, Rule::Assisted { .. }) || affordable(budget, 8 - t, fee)) =>
            {
                Some((errors, fee))
            }
            _ => None,
        };
        // Only the fixture reads the hidden route and epoch error, after the decision.
        let cheap = (history >> t) & 1;
        let (route, fee) = if let Some((errors, fee)) = request {
            requests |= 1 << t;
            // Account for a payable positive fee even on the terminal
            // failed attempt. An unfunded request cannot complete.
            paid += u8::from(fee > 0 && budget >= fee);
            let hint = Hint { epoch, route: cheap ^ ((errors >> t) & 1) };
            (choose(proof, Some(hint)).unwrap(), fee)
        } else if matches!(rule, Rule::Fixed) {
            (0, 0)
        } else {
            (memory.predict(), 0)
        };
        let work = if route == cheap { 1 } else { 5 };
        let Some(left) = budget.checked_sub(work + fee) else {
            assert_eq!(service.active, None);
            return (false, requests, paid);
        };
        budget = left;
        assert!(service.publish(proof, Some(Grant { epoch, route })));
        if !matches!(rule, Rule::Fixed) {
            memory.observe(route, work);
        }
    }
    (true, requests, paid)
}

// The low bit is the first cheap route. Bits 0 through 6 of transitions
// describe the seven changes. At a switch the new rule starts at step five.
fn group(history: u8) -> Option<usize> {
    match (history ^ (history >> 1)) & 127 {
        0 => Some(1),
        127 => Some(2),
        0b1111000 | 0b0000111 => Some(3),
        _ => None,
    }
}

fn check_consultation() {
    // Cheap routes 0,0,0,1,1,0,0,1 in chronological order.
    let history = 0b1001_1000;
    let value = |assumed, errors| Rule::Value { errors, fee: 1, assumed };
    assert!(complete(history, Rule::Assisted { errors: 0, fee: 1 }, 20));
    assert!(!complete(history, Rule::Reserved { errors: 0, fee: 1 }, 20));
    assert_eq!(replay(history, value(10, 0), 20), (true, 0b1110_0000));
    assert_eq!(replay(history, value(9, 0), 20), (false, 0b0000_0011));

    // Change the current and all later hidden bits independently. Even
    // when completion changes, the request through this epoch must agree.
    for t in 0..8 {
        let suffix = u8::MAX << t;
        let through = !(suffix << 1);
        for routes in [history, history ^ suffix] {
            for errors in [0, suffix] {
                let (_, requests) = replay(routes, value(10, errors), 20);
                assert_eq!(requests & through, 0b1110_0000 & through);
            }
        }
    }
    let cold = Memory::default();
    assert!(!consult(&cold, 8, 8, 1, 10));
    assert!(!consult(&cold, 8, 8, 0, 5));
    assert!(!consult(&cold, 40, 8, 1, 10));
    assert!(!consult(&cold, 9, 8, 1, 10));
    assert!(consult(&cold, 2, 1, 1, 10));
}

pub(super) fn run() {
    check_consultation();
    compare_value();
    const SCALE: u64 = 100_000_000;
    for budget in [16, 20, 24] {
        for p in [5u64, 7, 9, 10] {
            for fee in 0..=2 {
                // Sum over all eight independent error bits. Unused hints
                // have no effect and their probability mass sums to one.
                let mut rows = [[0u64; 6]; 4];
                let mut paired = [[0u64; 6]; 4];
                for h in 0..=u8::MAX {
                    let fixed = complete(h, Rule::Fixed, budget);
                    let local = complete(h, Rule::Adaptive, budget);
                    let mut success = 0;
                    let mut cells = [0u64; 6];
                    for errors in 0..=u8::MAX {
                        let k = errors.count_ones();
                        let weight = p.pow(8 - k) * (10 - p).pow(k);
                        if weight == 0 {
                            continue;
                        }
                        // Couple the error bit to the epoch even if one arm skips a hint.
                        let original = complete(h, Rule::Assisted { errors, fee }, budget);
                        let reserved = complete(h, Rule::Reserved { errors, fee }, budget);
                        cells[2 * usize::from(original) + usize::from(reserved)] += weight;
                        if original {
                            success += weight;
                        }
                        if reserved {
                            cells[4 + usize::from(local)] += weight;
                        }
                    }
                    assert!(success <= SCALE);
                    for i in [Some(0), group(h)].into_iter().flatten() {
                        for (sum, count) in paired[i].iter_mut().zip(cells) {
                            *sum += count;
                        }
                        let row = &mut rows[i];
                        row[0] += 1;
                        row[1] += u64::from(fixed);
                        row[2] += u64::from(local);
                        row[3] += success;
                        if local {
                            row[5] += SCALE - success;
                        } else {
                            row[4] += success;
                        }
                    }
                }
                if (budget, p, fee) == (20, 9, 1) {
                    assert_eq!(paired[0][1..3], [2_916_583_200, 595_213_920]);
                }
                assert_eq!(rows[0][1], rows[0][2]);
                if (budget, p, fee) == (16, 9, 1) {
                    assert_eq!(rows[0], [256, 37, 37, 3_781_800_000, 1_713_960_000, 1_632_160_000]);
                    assert_eq!(rows[3], [4, 2, 3, 291_600_000, 72_900_000, 81_300_000]);
                }
                let groups = ["uniform", "stable", "alternating", "switch"];
                for ((name, row), cells) in groups.into_iter().zip(rows).zip(paired) {
                    // Neither, reserved only, original only, both, then reserved
                    // successes split by adaptive failure and adaptive success.
                    assert_eq!(cells[..4].iter().sum::<u64>(), row[0] * SCALE);
                    assert_eq!(cells[2] + cells[3], row[3]);
                    assert_eq!(cells[1] + cells[3], cells[4] + cells[5]);
                    if fee == 0 {
                        assert_eq!(cells[1] + cells[2], 0);
                    }
                    println!("reserve {name} {budget} {p} {fee} {cells:?}");
                    assert_eq!(row[3] + row[5], row[2] * SCALE + row[4]);
                    println!("adaptive {name} {budget} {p} {fee} {row:?}");
                }
            }
        }
    }
}

// Uniform histories, independent epoch errors. Each row has mass
// 256 * 10^8. Divide by that mass for completion, mean paid hints,
// and paired win/loss probabilities (including unfinished runs).
fn compare_value() {
    const ASSUMED: u8 = 9;
    const ACTUAL: u64 = 9;
    let rules = |errors, fee| [
        Rule::Adaptive,
        Rule::Assisted { errors, fee },
        Rule::Reserved { errors, fee },
        Rule::Value { errors, fee, assumed: ASSUMED },
    ];

    // Even with no errors, buying twice leaves balances 18,16,15,
    // 10,5,0 on routes 00011010. The seventh recovery fails.
    let trace = rules(0, 1).map(|r| measured(0x58, r, 20));
    assert_eq!(trace.map(|x| x.0), [true, true, true, false]);
    assert_eq!(trace[3], (false, 3, 2));

    for budget in [16, 20, 24] {
        for fee in 0..=2 {
            let mut totals = [0u64; 14];
            let mut mass = 0;
            for history in 0..=u8::MAX {
                for errors in 0..=u8::MAX {
                    let k = errors.count_ones();
                    let weight = ACTUAL.pow(8 - k) * (10 - ACTUAL).pow(k);
                    mass += weight;
                    let arms = rules(errors, fee).map(|r| measured(history, r, budget));
                    for (i, (done, _, paid)) in arms.into_iter().enumerate() {
                        totals[i] += weight * u64::from(done);
                        totals[4 + i] += weight * u64::from(paid);
                        if i < 3 && done != arms[3].0 {
                            totals[8 + 2 * i + usize::from(done)] += weight;
                        }
                    }
                }
            }
            assert_eq!(mass, 25_600_000_000);
            for i in 0..3 {
                assert_eq!(totals[3] + totals[9 + 2 * i], totals[i] + totals[8 + 2 * i]);
            }
            if (budget, fee) == (20, 1) {
                assert_eq!(totals[3], 19_394_685_856);
                assert_eq!(totals[7], 159_467_536_640);
                assert_eq!(totals[12..], [7_474_167_756, 1_705_881_900]);
            }
            // Four completions then four paid counts in rules order,
            // then value-only / comparator-only for each other arm.
            println!("value {budget} {ACTUAL} {ASSUMED} {fee} {totals:?}");
        }
    }
}
