//! Two failures of a synthetic service with three candidate recovery routes.
//! Each bit denotes a route independently verified as drained and separated
//! from old work. The verifier and authorizer are trusted fixtures. Advice
//! can rank eligible routes but cannot change either input. Epochs do not
//! wrap here. The final comparison and publication are one host operation.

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
}
