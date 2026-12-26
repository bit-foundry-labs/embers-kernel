//! Compare eight consecutive recoveries under a single budget.
//! The scheduler sees its own past charges. Only the synthetic signal
//! generator and the environment know the current cheap route.

use super::{choose, Evidence, Grant, Hint, Service};

#[derive(Clone, Copy)]
enum Rule {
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
    samples: usize,
}

impl Memory {
    fn predict(&self) -> u8 {
        self.last ^ u8::from(self.flipped)
    }

    fn observe(&mut self, route: u8, work: u8) {
        // With exactly two routes and known prices, a miss reveals the other.
        let cheap = route ^ u8::from(work == 5);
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

fn complete(history: u8, rule: Rule, mut budget: u8) -> bool {
    let mut service = Service::default();
    let mut memory = Memory::default();
    for t in 0..8 {
        service.fail();
        let epoch = service.epoch;
        let proof = Evidence { epoch, eligible: 3 };
        let cheap = (history >> t) & 1;
        let (route, fee) = match rule {
            Rule::Fixed => (0, 0),
            Rule::Assisted { errors, fee } | Rule::Reserved { errors, fee }
                if (t < 2 || memory.surprised)
                    && (matches!(rule, Rule::Assisted { .. }) || affordable(budget, 8 - t, fee)) =>
            {
                let hint = Hint { epoch, route: cheap ^ ((errors >> t) & 1) };
                (choose(proof, Some(hint)).unwrap(), fee)
            }
            _ => (memory.predict(), 0),
        };
        let work = if route == cheap { 1 } else { 5 };
        let Some(left) = budget.checked_sub(work + fee) else {
            assert_eq!(service.active, None);
            return false;
        };
        budget = left;
        assert!(service.publish(proof, Some(Grant { epoch, route })));
        if !matches!(rule, Rule::Fixed) {
            memory.observe(route, work);
        }
    }
    true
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

pub(super) fn run() {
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
