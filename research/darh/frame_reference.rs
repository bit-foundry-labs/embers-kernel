//! DARH v2: standalone host-side Rust predicate; no kernel integration.
//! Uses u128 for an exclusive virtual endpoint of 2^64.
use std::collections::BTreeSet;
use std::{env, fs};

const PAGE: u128 = 4096;
const HUGE: u128 = PAGE * 512;
const U64_END: u128 = 1u128 << 64;
const VBASE: u128 = 0xffff_8000_0000_0000;
const PHYS: u128 = 0x20_0000;

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
struct Span {
    start: u128,
    end: u128,
}
#[derive(Clone, Copy, Debug)]
struct Leaf {
    va: u128,
    pa: u128,
    size: u128,
}
#[derive(Clone, Debug)]
struct Dependency {
    name: String,
    span: Span,
    leaves: Vec<Leaf>,
}
#[derive(Clone, Debug, PartialEq, Eq)]
struct Identity {
    boot: String,
    digest: String,
    revision: u64,
    root: u128,
}
#[derive(Clone, Debug)]
struct Capture {
    id: Identity,
    candidate: Vec<Span>,
    dependencies: Vec<Dependency>,
    complete: bool,
    sealed: bool,
}

fn span(start: u128, end: u128) -> Span {
    Span { start, end }
}
fn limit(bits: u32) -> Option<u128> {
    (36..=52).contains(&bits).then(|| 1u128 << bits)
}
fn valid_va(s: Span) -> bool {
    let low_end = 1u128 << 47;
    let high_start = U64_END - low_end;
    s.start < s.end && s.end <= U64_END && (s.end <= low_end || s.start >= high_start)
}
fn normalize(input: &[Span], bits: u32) -> Option<Vec<Span>> {
    let max = limit(bits)?;
    if input.is_empty() {
        return None;
    }
    let mut sorted = input.to_vec();
    sorted.sort_unstable();
    let mut result: Vec<Span> = Vec::new();
    for s in sorted {
        if s.start >= s.end || s.end > max || s.start % PAGE != 0 || s.end % PAGE != 0 {
            return None;
        }
        if let Some(prev) = result.last_mut() {
            if prev.end > s.start {
                return None;
            }
            if prev.end == s.start {
                prev.end = s.end;
                continue;
            }
        }
        result.push(s);
    }
    Some(result)
}
fn translate(dep: &Dependency, bits: u32) -> Option<Vec<Span>> {
    let max = limit(bits)?;
    if !valid_va(dep.span) {
        return None;
    }
    let mut leaves = dep.leaves.clone();
    leaves.sort_unstable_by_key(|leaf| leaf.va);
    let mut earlier_end = 0;
    for l in &leaves {
        if l.size != PAGE && l.size != HUGE {
            return None;
        }
        let vend = l.va.checked_add(l.size)?;
        let pend = l.pa.checked_add(l.size)?;
        if !valid_va(span(l.va, vend))
            || l.va % l.size != 0
            || l.pa % l.size != 0
            || pend > max
            || l.va < earlier_end
        {
            return None;
        }
        earlier_end = vend;
    }
    let mut cursor = dep.span.start;
    let mut frames = Vec::new();
    for l in leaves {
        if cursor >= dep.span.end {
            break;
        }
        let vend = l.va.checked_add(l.size)?;
        if vend <= cursor {
            continue;
        }
        if l.va > cursor {
            return None;
        }
        let stop = dep.span.end.min(vend);
        let first = l.pa.checked_add(cursor.checked_sub(l.va)?)?;
        let last = l.pa.checked_add(stop.checked_sub(l.va)?)?;
        let ceil = last.checked_add(PAGE - 1)? / PAGE * PAGE;
        frames.push(span(first / PAGE * PAGE, ceil));
        cursor = stop;
    }
    (cursor == dep.span.end).then_some(frames)
}
fn overlap(a: Span, b: Span) -> bool {
    a.start < b.end && b.start < a.end
}
fn review(c: &Capture, expected: &Capture, bits: u32) -> bool {
    let Some(max) = limit(bits) else {
        return false;
    };
    let i = &c.id;
    if i.boot.is_empty()
        || i.digest.len() != 64
        || !i
            .digest
            .bytes()
            .all(|x| matches!(x, b'0'..=b'9' | b'a'..=b'f'))
        || i.digest.bytes().all(|x| x == b'0')
        || i.revision == 0
        || i.root == 0
        || i.root >= max
        || i.root % PAGE != 0
        || i != &expected.id
        || !c.complete
        || !c.sealed
    {
        return false;
    }
    let Some(candidate) = normalize(&c.candidate, bits) else {
        return false;
    };
    let Some(expected_candidate) = normalize(&expected.candidate, bits) else {
        return false;
    };
    if candidate != expected_candidate {
        return false;
    }
    let mut names = BTreeSet::new();
    let mut used = vec![span(i.root, i.root + PAGE)];
    for dep in &c.dependencies {
        if dep.name.is_empty() || !names.insert(dep.name.as_str()) {
            return false;
        }
        let Some(backing) = translate(dep, bits) else {
            return false;
        };
        used.extend(backing);
    }
    !candidate
        .iter()
        .any(|a| used.iter().any(|b| overlap(*a, *b)))
}
fn capture(candidate: Vec<Span>, dependencies: Vec<Dependency>, root: u128) -> Capture {
    Capture {
        id: Identity {
            boot: "boot-a".into(),
            digest: "a".repeat(64),
            revision: 1,
            root,
        },
        candidate,
        dependencies,
        complete: true,
        sealed: true,
    }
}
fn check_fixture(path: &str) {
    let data = fs::read_to_string(path).expect("read case table");
    let mut lines = data.lines();
    assert_eq!(lines.next(), Some("backing\tstart\tend\tmask\teligible"));
    let (mut checked, mut passed) = (0usize, 0usize);
    let mut seen = BTreeSet::new();
    for line in lines {
        assert!(seen.insert(line), "duplicate fixture");
        let fields: Vec<&str> = line.split('\t').collect();
        assert_eq!(fields.len(), 5, "fixture format");
        let backing: Vec<u128> = fields[0].split(',').map(|x| x.parse().unwrap()).collect();
        let start: u128 = fields[1].parse().unwrap();
        let end: u128 = fields[2].parse().unwrap();
        let mask: u8 = fields[3].parse().unwrap();
        assert!((1..=3).contains(&backing.len()) && backing.iter().all(|&f| f < 4));
        assert!(start < end && end <= PAGE * backing.len() as u128);
        assert!((1..=15).contains(&mask));
        let expected = match fields[4] {
            "0" => false,
            "1" => true,
            _ => panic!("bad decision"),
        };
        let leaves = backing
            .iter()
            .enumerate()
            .map(|(n, &frame)| Leaf {
                va: VBASE + n as u128 * PAGE,
                pa: PHYS + frame * PAGE,
                size: PAGE,
            })
            .collect();
        let dep = Dependency {
            name: "live".into(),
            span: span(VBASE + start, VBASE + end),
            leaves,
        };
        let candidate = (0u8..4)
            .filter(|&i| mask & (1u8 << i) != 0)
            .map(|i| span(PHYS + i as u128 * PAGE, PHYS + (i as u128 + 1) * PAGE))
            .collect();
        let c = capture(candidate, vec![dep], PHYS + 8 * PAGE);
        let actual = review(&c, &c, 40);
        assert_eq!(actual, expected, "case {}", line);
        checked += 1;
        if actual {
            passed += 1;
        }
    }
    assert_eq!((checked, passed), (48600, 16200), "fixture count mismatch");
    println!(
        "Rust cross-check: {checked} exact fixture decisions; {passed} eligible; {} rejected",
        checked - passed
    );
}
fn controls() {
    let stack = span(PHYS, PHYS + 16 * PAGE);
    let root = PHYS + 20 * PAGE;
    let good = capture(vec![stack], vec![], root);
    assert!(review(&good, &good, 40));
    let broad = capture(vec![span(PHYS, PHYS + 107 * PAGE)], vec![], root);
    assert!(!review(&broad, &broad, 40));
    let mut bad = good.clone();
    bad.id.revision += 1;
    assert!(!review(&bad, &good, 40));
    bad = good.clone();
    bad.id.boot = "boot-b".into();
    assert!(!review(&bad, &good, 40));
    bad = good.clone();
    bad.id.digest = "b".repeat(64);
    assert!(!review(&bad, &good, 40));
    bad = good.clone();
    bad.id.root += PAGE;
    assert!(!review(&bad, &good, 40));
    bad = good.clone();
    bad.candidate = vec![span(PHYS, PHYS + 15 * PAGE)];
    assert!(!review(&bad, &good, 40));
    bad = good.clone();
    bad.sealed = false;
    assert!(!review(&bad, &bad, 40));
    bad = good.clone();
    bad.complete = false;
    assert!(!review(&bad, &bad, 40));
    bad = good.clone();
    bad.candidate = vec![stack, stack];
    assert!(!review(&bad, &bad, 40));
    bad = good.clone();
    bad.candidate = vec![span(PHYS, PHYS + 1)];
    assert!(!review(&bad, &bad, 40));
    bad = good.clone();
    bad.id.root = 1u128 << 40;
    assert!(!review(&bad, &bad, 40));
    let leaf = Leaf {
        va: VBASE,
        pa: PHYS,
        size: PAGE,
    };
    let huge = Leaf {
        va: VBASE,
        pa: PHYS,
        size: HUGE,
    };
    let adjacent = Leaf {
        va: VBASE,
        pa: PHYS + 16 * PAGE,
        size: PAGE,
    };
    let check = |start, end, leaves, expected| {
        let c = capture(
            vec![stack],
            vec![Dependency {
                name: "live".into(),
                span: span(start, end),
                leaves,
            }],
            root,
        );
        assert_eq!(review(&c, &c, 40), expected);
    };
    check(VBASE + PAGE - 1, VBASE + PAGE, vec![leaf], false);
    check(VBASE + PAGE, VBASE + PAGE + 1, vec![huge], false);
    check(VBASE, VBASE + 1, vec![adjacent], true);
    check(VBASE + 16 * PAGE, VBASE + 16 * PAGE + 1, vec![huge], true);
    check(VBASE, VBASE + PAGE + 1, vec![adjacent], false);
    check(VBASE, VBASE + 1, vec![adjacent, adjacent], false);
    check(
        VBASE,
        VBASE + 1,
        vec![Leaf {
            pa: adjacent.pa + 1,
            ..adjacent
        }],
        false,
    );
    check(1u128 << 47, (1u128 << 47) + 1, vec![], false);
    check(U64_END - 1, U64_END + 1, vec![], false);
    check(VBASE, VBASE, vec![], false);
    check(
        VBASE + PAGE - 1,
        VBASE + PAGE + 1,
        vec![
            adjacent,
            Leaf {
                va: VBASE + PAGE,
                ..leaf
            },
        ],
        false,
    );
    println!("Rust targeted controls passed (identity, extent, 4KiB/2MiB alias, gaps and invalid ranges)");
}
fn main() {
    let path = env::args()
        .nth(1)
        .expect("usage: frame_reference frame_cases.tsv");
    check_fixture(&path);
    controls();
}
