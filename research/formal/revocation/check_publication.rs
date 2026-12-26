//! Compare host publication decisions to the pinned TLC graph, not to a state count.
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug)]
struct View {
    revision: u8,
    snapshot: Option<(u8, bool)>,
    drained: bool,
    released: bool,
}

impl View {
    fn can_publish(self, same_revision: impl Fn(u8, u8) -> bool) -> bool {
        !self.released
            && self.drained
            && matches!(self.snapshot, Some((r, false)) if same_revision(r, self.revision))
    }
}

// Only the pinned TLC DOT subset is accepted. Keep ground-truth coupling
// out of the policy input. B is permanently busy in this experiment.
fn decode(label: &str) -> View {
    let label = label.replace("\\\"", "\"");
    let mut fields = BTreeMap::new();
    for item in label.split("\\n") {
        let (key, value) = item.strip_prefix("/\\\\ ").unwrap().split_once(" = ").unwrap();
        assert!(fields.insert(key, value).is_none());
    }
    assert_eq!(fields.len(), 13);
    assert_eq!(fields["closed"], "TRUE");
    assert_eq!(fields["cancelled"], r#"{"B"}"#);
    let flag = |name: &str| match fields[name] {
        "TRUE" => true,
        "FALSE" => false,
        _ => panic!("invalid flag {name}"),
    };
    let cleared = |name: &str| match fields[name] {
        r#"{"B"}"# => true,
        r#"{"A", "B"}"# => false,
        _ => panic!("invalid outstanding set {name}"),
    };
    let acknowledged = match (fields["invalidated"], fields["receipts"]) {
        ("{}", "{}") => false,
        (r#"{"A"}"#, r#"{<<"A", 1>>}"#) => true,
        _ => panic!("inconsistent receipt"),
    };
    let released = match fields["reused"] {
        "{}" => false,
        r#"{"A"}"# => true,
        _ => panic!("unexpected owner"),
    };
    let revision = fields["revision"].parse::<u8>().unwrap();
    let sampled = fields["sampled"].parse::<u8>().unwrap();
    assert!(sampled <= revision && revision <= 2);
    let _truth = flag("shared");
    let snapshot = flag("known").then_some((sampled, flag("sawShared")));
    let (cpu, device, copies) = (cleared("cpu"), cleared("device"), cleared("copies"));
    View {
        revision,
        snapshot,
        drained: cpu && device && copies && acknowledged,
        released,
    }
}

fn main() {
    let graph = std::fs::read_to_string(std::env::args().nth(1).unwrap()).unwrap();
    let mut states = BTreeMap::new();
    let mut edges = BTreeSet::new();
    for line in graph.lines() {
        if line.contains(" -> ") {
            let mut parts = line.split_whitespace();
            let from = parts.next().unwrap();
            assert_eq!(parts.next(), Some("->"));
            edges.insert((from, parts.next().unwrap()));
        } else if let Some((id, rest)) = line.split_once(" [label=\"") {
            let label = rest.rsplit_once('"').unwrap().0;
            assert!(states.insert(id, decode(label)).is_none());
        }
    }
    assert_eq!((states.len(), edges.len()), (291, 1278));
    let mut permitted = BTreeSet::new();
    for (from, to) in edges {
        if !states[from].released && states[to].released {
            permitted.insert(from);
        }
    }
    assert_eq!(permitted.len(), 3);
    let mut cached = 0;
    let mut wrapped = 0;
    for (id, view) in states {
        let expected = permitted.contains(id);
        assert_eq!(view.can_publish(|a, b| a == b), expected, "{id}: {view:?}");
        cached += usize::from(view.can_publish(|_, _| true) && !expected);
        wrapped += usize::from(view.can_publish(|a, b| a % 2 == b % 2) && !expected);
    }
    assert_eq!((cached, wrapped), (6, 2));
    println!("PASS: 291 publication decisions, 3 permits, 6 cached and 2 parity disagreements");
}
