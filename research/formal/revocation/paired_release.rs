//! Measure the immediate cost of withholding publication in ReleaseProgress.
//! Run from research/formal/revocation with the pinned TLC 1.7.4 JAR.
//! java -jar "$JAR" -workers 1 -dump dot graph -config ReleaseProgress.cfg ReleaseProgress.tla
//! rustc --edition=2021 paired_release.rs -o /tmp/paired && /tmp/paired graph.dot
//!
//! A is drained, B remains busy, and the previous sample is truthful but stale.
//! Pair states identical in every field except actual coupling. An adviser sees
//! only the old sample and revisions. It never supplies release authority.
//! Score each pair once, regardless of how many paths reach its endpoints.
//! Quarantine means withholding for this decision even after a fresh sample.
//! A blocked decision measures a missed opportunity, not indefinite starvation.

use std::collections::{BTreeMap, BTreeSet};

type Fields = BTreeMap<String, String>;

fn decode(label: &str) -> Fields {
    let label = label.replace("\\\"", "\"");
    let mut fields = Fields::new();
    for item in label.split("\\n") {
        let (key, value) = item.strip_prefix("/\\\\ ").unwrap().split_once(" = ").unwrap();
        assert!(fields.insert(key.into(), value.into()).is_none());
    }
    assert_eq!(fields.len(), 13);
    fields
}

fn main() {
    let graph = std::fs::read_to_string(std::env::args().nth(1).unwrap()).unwrap();
    let mut states = BTreeMap::new();
    let mut edges = BTreeSet::new();
    for line in graph.lines() {
        if let Some((a, rest)) = line.split_once(" -> ") {
            edges.insert((a.trim(), rest.split_whitespace().next().unwrap()));
        } else if let Some((id, rest)) = line.split_once(" [label=\"") {
            let label = rest.rsplit_once('"').unwrap().0;
            assert!(states.insert(id, decode(label)).is_none());
        }
    }
    assert_eq!((states.len(), edges.len()), (291, 1278));
    let mut pairs = BTreeMap::<Fields, BTreeMap<bool, &str>>::new();
    for (&id, state) in &states {
        if state["known"] == "TRUE"
            && state["sampled"] != state["revision"]
            && state["reused"] == "{}"
            && state["receipts"] == r#"{<<"A", 1>>}"#
            && ["cpu", "device", "copies"].iter().all(|&k| state[k] == r#"{"B"}"#)
        {
            let mut view = state.clone();
            let coupled = match view.remove("shared").unwrap().as_str() {
                "TRUE" => true,
                "FALSE" => false,
                _ => panic!("invalid coupling"),
            };
            assert!(pairs.entry(view).or_default().insert(coupled, id).is_none());
        }
    }
    assert_eq!(pairs.len(), 6);
    let publish = |id: &str| {
        edges.iter().any(|&(a, b)| a == id && states[b]["reused"] == r#"{"A"}"#)
    };
    let mut scores = [(0, 0); 4];
    for (view, pair) in pairs {
        assert_eq!(pair.len(), 2);
        let cached = view["sawShared"] == "FALSE";
        for (coupled, id) in pair {
            // Follow exactly one Observe edge without permitting another edit.
            let mut observed = states[id].clone();
            observed.insert("sampled".into(), view["revision"].clone());
            observed.insert("sawShared".into(), states[id]["shared"].clone());
            let mut matches = edges.iter().filter_map(|&(a, b)| {
                (a == id && states[b] == observed).then_some(b)
            });
            let fresh = matches.next().unwrap();
            assert!(matches.next().is_none());
            let decisions = [publish(fresh), publish(id), false, cached];
            for (score, permit) in scores.iter_mut().zip(decisions) {
                score.0 += i32::from(coupled && permit);
                score.1 += i32::from(!coupled && !permit);
            }
        }
    }
    for (name, (unsafe_count, blocked)) in ["fresh", "stale", "quarantine", "cached"]
        .into_iter()
        .zip(scores)
    {
        println!("{name}: {unsafe_count}/6 false permits, {blocked}/6 blocked");
    }
    assert_eq!(scores, [(0, 0), (0, 6), (0, 6), (3, 3)]);
}
