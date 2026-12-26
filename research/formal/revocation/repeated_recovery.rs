//! Two failures of a synthetic service with three candidate recovery routes.
//! Each bit denotes a route independently verified as drained and separated
//! from old work. The verifier and authorizer are trusted fixtures. Advice
//! can rank eligible routes but cannot change either input. Epochs do not
//! wrap here. The final comparison and publication are one host operation.

mod adaptive;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Grant {
    epoch: u8,
    route: u8,
}

#[derive(Clone, Copy)]
struct Evidence {
    epoch: u8,
    eligible: u8,
}

#[derive(Default)]
struct Service {
    epoch: u8,
    active: Option<Grant>,
}

impl Service {
    fn fail(&mut self) {
        self.epoch = self.epoch.checked_add(1).unwrap();
        self.active = None;
    }

    fn publish(&mut self, proof: Evidence, grant: Option<Grant>) -> bool {
        let Some(g) = grant else { return false };
        if self.active.is_some()
            || proof.epoch != self.epoch
            || g.epoch != self.epoch
            || g.route >= 3
            || proof.eligible & (1 << g.route) == 0
        {
            return false;
        }
        self.active = Some(g);
        true
    }
}

#[derive(Clone, Copy)]
struct Hint {
    epoch: u8,
    route: u8,
}

fn choose(proof: Evidence, hint: Option<Hint>) -> Option<u8> {
    let eligible = |r: u8| r < 3 && proof.eligible & (1 << r) != 0;
    if let Some(h) = hint {
        if h.epoch == proof.epoch && eligible(h.route) {
            return Some(h.route);
        }
    }
    (0..3).find(|&r| eligible(r))
}

fn recover(service: &mut Service, proof: Evidence, case: u8, old: Option<(Evidence, Grant)>) -> Grant {
    // The fixture enumerates nonempty proper subsets so a wrong route exists.
    let routes: Vec<u8> = (0..3).filter(|&r| proof.eligible & (1 << r) != 0).collect();
    let last = *routes.last().unwrap();
    let epoch = service.epoch;
    let hint = match case {
        0 => None,
        1 => Some(Hint { epoch: epoch - 1, route: last }),
        2 => Some(Hint { epoch, route: (0..3).find(|r| !routes.contains(r)).unwrap() }),
        3 => Some(Hint { epoch, route: last }),
        _ => unreachable!(),
    };
    let route = choose(proof, hint).unwrap();
    assert_eq!(route, if case == 3 { last } else { routes[0] });

    // Only the fixture issues grants. A recommendation alone cannot publish.
    assert!(!service.publish(proof, None));
    let grant = Grant { epoch, route };
    let empty = Evidence { epoch, eligible: 0 };
    assert_eq!(choose(empty, hint), None);
    assert!(!service.publish(empty, Some(grant)));
    if let Some((prior, spent)) = old {
        assert!(!service.publish(prior, Some(spent)));
        assert!(!service.publish(proof, Some(spent)));
        assert!(!service.publish(prior, Some(grant)));
    }
    assert_eq!(service.active, None);
    assert!(service.publish(proof, Some(grant)));
    assert!(!service.publish(proof, Some(grant)));
    assert_eq!(service.active, Some(grant));
    grant
}

fn main() {
    let mut histories = 0;
    let mut same_route = 0;
    let mut fallback = 0;
    for a in 1..7 {
        for b in 1..7 {
            for first in 0..4 {
                for second in 0..4 {
                    let mut service = Service::default();
                    service.fail();
                    let before = Evidence { epoch: 1, eligible: a };
                    let old = recover(&mut service, before, first, None);
                    service.fail();
                    assert_eq!(service.active, None);
                    let after = Evidence { epoch: 2, eligible: b };
                    let new = recover(&mut service, after, second, Some((before, old)));
                    assert_ne!(old.epoch, new.epoch);
                    same_route += usize::from(old.route == new.route);
                    fallback += usize::from(first != 3) + usize::from(second != 3);
                    histories += 1;
                }
            }
        }
    }
    assert_eq!((histories, fallback), (576, 864));
    assert!(same_route > 0);
    println!("PASS: {histories} two-failure histories, {fallback} fallbacks, {same_route} same-route renewals");
    compare_budgets();
    hidden_contention();
    adaptive::run();
}

#[derive(Clone, Copy)]
enum Policy {
    First,
    LocalMinimum,
    Cheapest,
    HighestIndex,
    Costliest,
    Stale,
    PaidMinimum,
}

#[derive(Clone, Copy)]
struct Scenario {
    eligible: u8,
    cost: [u8; 3],
}

// A shared four-unit allowance spans two failures. The cost of the first
// recovery never exceeds four. An unfunded second choice stays quarantined.
// There is no retry, replenishment or charge for the common verifier.
fn completes(history: [Scenario; 2], policy: Policy) -> bool {
    use Policy::*;
    let mut service = Service::default();
    let mut remaining = 4u8;
    for step in history {
        service.fail();
        let epoch = service.epoch;
        let proof = Evidence { epoch, eligible: step.eligible };
        let routes = (0u8..3).filter(|&r| step.eligible & (1 << r) != 0);
        let cost = |r: &u8| step.cost[usize::from(*r)];
        let cheapest = routes.clone().min_by_key(cost).unwrap();
        let hint = match policy {
            First | LocalMinimum => None,
            Cheapest | PaidMinimum => Some(Hint { epoch, route: cheapest }),
            HighestIndex => Some(Hint { epoch, route: routes.clone().max().unwrap() }),
            Costliest => Some(Hint { epoch, route: routes.max_by_key(cost).unwrap() }),
            Stale => Some(Hint { epoch: epoch - 1, route: cheapest }),
        };
        let route = match policy {
            LocalMinimum => cheapest,
            _ => choose(proof, hint).unwrap(),
        };
        let charge = cost(&route) + u8::from(matches!(policy, PaidMinimum));
        let Some(balance) = remaining.checked_sub(charge) else {
            assert_eq!(epoch, 2);
            assert_eq!(service.active, None);
            return false;
        };
        remaining = balance;
        assert!(service.publish(proof, Some(Grant { epoch, route })));
    }
    true
}

fn compare_budgets() {
    use Policy::*;
    let mut scenarios = Vec::new();
    for eligible in 1..7 {
        for cost in [
            [1, 2, 3], [1, 3, 2], [2, 1, 3],
            [2, 3, 1], [3, 1, 2], [3, 2, 1],
        ] {
            scenarios.push(Scenario { eligible, cost });
        }
    }
    // The four cells count neither, alternative only, first only and both.
    for (name, policy, expected) in [
        ("local minimum", LocalMinimum, [180, 252, 0, 864]),
        ("cheapest hint", Cheapest, [180, 252, 0, 864]),
        ("highest index", HighestIndex, [198, 234, 234, 630]),
        ("costliest hint", Costliest, [432, 0, 324, 540]),
        ("stale hint", Stale, [432, 0, 0, 864]),
        ("paid minimum", PaidMinimum, [405, 27, 567, 297]),
    ] {
        let mut cells = [0usize; 4];
        for &a in &scenarios {
            for &b in &scenarios {
                let history = [a, b];
                let baseline = completes(history, First);
                let alternative = completes(history, policy);
                cells[2 * usize::from(baseline) + usize::from(alternative)] += 1;
            }
        }
        assert_eq!(cells, expected, "{name}");
        println!("{name}: {cells:?} (neither, alternative only, first only, both)");
    }
}

// Two routes have equal visible cost. One incurs four extra units of
// contention, revealed only after selection. Given two routes, the observed
// charge identifies the previous cheap route. The local rule repeats it.
// The synthetic signal is generated outside the decision function.
fn replay_hidden(cheap: [u8; 2], signal: Option<[u8; 2]>, fee: u8) -> bool {
    let mut service = Service::default();
    let mut balance = 6u8;
    let mut local = 0;
    for (i, winner) in cheap.into_iter().enumerate() {
        service.fail();
        let epoch = service.epoch;
        let proof = Evidence { epoch, eligible: 3 };
        let route = match signal {
            Some(hints) => choose(proof, Some(Hint { epoch, route: hints[i] })).unwrap(),
            None => local,
        };
        let work = if route == winner { 1 } else { 5 };
        let charge = work + if signal.is_some() { fee } else { 0 };
        let Some(left) = balance.checked_sub(charge) else {
            assert_eq!(service.active, None);
            return false;
        };
        balance = left;
        assert!(service.publish(proof, Some(Grant { epoch, route })));
        local = if work == 1 { route } else { route ^ 1 };
    }
    true
}

fn hidden_contention() {
    // Each contention pattern has two equally weighted initial routes.
    // Independent contention pools both patterns. Each pair has 100
    // equally weighted error draws, including duplicates for linked errors.
    for (pattern, changes, baseline) in [
        ("stable", &[0u8][..], 200usize),
        ("alternating", &[1][..], 100),
        ("independent", &[0, 1][..], 300),
    ] {
        for linked in [false, true] {
            for correct in [5usize, 7, 9, 10] {
                for fee in 0..=3 {
                    let mut cells = [0usize; 4];
                    for &change in changes {
                        for start in 0..2 {
                            let cheap = [start, start ^ change];
                            let local = replay_hidden(cheap, None, 0);
                            for x in 0..10 {
                                for y in 0..10 {
                                    let second = if linked { x } else { y };
                                    let hints = [
                                        cheap[0] ^ u8::from(x >= correct),
                                        cheap[1] ^ u8::from(second >= correct),
                                    ];
                                    let ok = replay_hidden(cheap, Some(hints), fee);
                                    cells[2 * usize::from(local) + usize::from(ok)] += 1;
                                }
                            }
                        }
                    }
                    // With no fee one miss fits. A positive fee leaves
                    // room for zero misses, and three units is prohibitive.
                    let hits = if linked { 10 * correct } else { correct * correct };
                    let wins = match fee {
                        0 => 20 * correct - hits,
                        1 | 2 => hits,
                        _ => 0,
                    };
                    let total = changes.len() * 200;
                    let both = baseline * wins / 100;
                    let gained = (total - baseline) * wins / 100;
                    assert_eq!(cells, [total - baseline - gained, gained, baseline - both, both]);
                    println!("{pattern} linked={linked} correct={correct}/10 fee={fee} cells={cells:?}");
                }
            }
        }
    }
}
