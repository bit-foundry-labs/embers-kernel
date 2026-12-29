//! Host-only inventory consistency check for #110. The expected capture and
//! frame lists must come from outside the observations. Labels are not authenticated.
//! A partial live check cannot satisfy the two-root transition inventory.
#[cfg(test)]
use super::indices;
#[cfg(not(test))]
#[allow(dead_code)]
mod page_walk;
#[cfg(not(test))]
use page_walk::indices;
#[cfg(not(test))]
mod load_capture;

#[cfg(not(test))]
fn main() -> std::process::ExitCode {
    load_capture::run()
}

const PAGE: u64 = 4096;
// One extent per role in this fixture. Real inventories can need more.
#[cfg(test)]
const ROLES: [&str; 14] = [
    "text",
    "rodata",
    "data",
    "bss",
    "boot stack",
    "allocator",
    "boot map",
    "transition stack",
    "GDT",
    "IDT",
    "TSS",
    "IST1",
    "old tables",
    "bootloader storage",
];

#[derive(Clone, Copy, PartialEq, Eq)]
struct Capture {
    elf_sha256: [u8; 32],
    boot: u128,
    sample: u64,
    inherited_root: u64,
}

#[derive(Clone, PartialEq, Eq)]
struct Extent {
    role: &'static str,
    start: u64,
    bytes: u64,
    // Physical frame bases in ascending virtual page order, including partial pages.
    frames: Vec<u64>,
}

#[derive(Clone)]
struct Observation {
    capture: Capture,
    root: u64,
    extent: Extent,
}

#[derive(Debug, PartialEq, Eq)]
enum Reject {
    Identity,
    Inventory,
    Extent,
    Backing,
}

fn frame_base(address: u64) -> bool {
    address != 0 && address.is_multiple_of(PAGE) && address < (1 << 52)
}

fn complete(e: &Extent) -> bool {
    let Some(last) = e.bytes.checked_sub(1).and_then(|n| e.start.checked_add(n)) else {
        return false;
    };
    indices(e.start).is_ok()
        && indices(last).is_ok()
        && (e.start >> 47) == (last >> 47)
        && last / PAGE - e.start / PAGE + 1 == e.frames.len() as u64
        && e.frames.iter().copied().all(frame_base)
}

#[cfg(test)]
fn validate(
    expected: Capture,
    candidate: u64,
    required: &[Extent],
    rows: &[Observation],
) -> Result<(), Reject> {
    if expected.inherited_root == candidate || !frame_base(candidate) {
        return Err(Reject::Identity);
    }
    check_rows(
        expected,
        &[expected.inherited_root, candidate],
        &ROLES,
        required,
        rows,
    )
}

fn check_rows(
    expected: Capture,
    roots: &[u64],
    roles: &[&str],
    required: &[Extent],
    rows: &[Observation],
) -> Result<(), Reject> {
    if expected.boot == 0
        || expected.sample == 0
        || expected.elf_sha256 == [0; 32]
        || !frame_base(expected.inherited_root)
        || rows
            .iter()
            .any(|r| r.capture != expected || !roots.contains(&r.root))
    {
        return Err(Reject::Identity);
    }
    // Exact counts plus one match per key exclude duplicates and unknown roles.
    if required.len() != roles.len() || rows.len() != roots.len() * roles.len() {
        return Err(Reject::Inventory);
    }
    for &role in roles {
        let spec = required
            .iter()
            .find(|e| e.role == role)
            .ok_or(Reject::Inventory)?;
        if !complete(spec) {
            return Err(Reject::Extent);
        }
        for &root in roots {
            let row = rows
                .iter()
                .find(|r| r.root == root && r.extent.role == role)
                .ok_or(Reject::Inventory)?;
            let actual = &row.extent;
            if (actual.start, actual.bytes) != (spec.start, spec.bytes) || !complete(actual) {
                return Err(Reject::Extent);
            }
            if actual.frames != spec.frames {
                return Err(Reject::Backing);
            }
        }
    }
    Ok(())
}

#[cfg(test)]
const CAPTURE: Capture = Capture {
    elf_sha256: [0x42; 32],
    boot: 7,
    sample: 2,
    inherited_root: 0x1000,
};
#[cfg(test)]
const CANDIDATE: u64 = 0x9000;

#[cfg(test)]
fn fixture() -> (Vec<Extent>, Vec<Observation>) {
    let mut specs = Vec::new();
    let mut rows = Vec::new();
    for (i, role) in ROLES.into_iter().enumerate() {
        let va = 0xffff_ffff_8000_0000 + i as u64 * 16 * PAGE;
        let pa = 0x200000 + i as u64 * 16 * PAGE;
        let (offset, pages, count) = match role {
            "IST1" => (16, 4, 5),
            "transition stack" => (0, 4, 4),
            _ => (0, 1, 1),
        };
        let extent = Extent {
            role,
            start: va + offset,
            bytes: pages * PAGE,
            frames: (0..count).map(|j| pa + 2 * j * PAGE).collect(),
        };
        for root in [CAPTURE.inherited_root, CANDIDATE] {
            rows.push(Observation {
                capture: CAPTURE,
                root,
                extent: extent.clone(),
            });
        }
        specs.push(extent);
    }
    (specs, rows)
}

#[test]
fn complete_pair_is_order_independent_but_capture_is_pinned() {
    let (specs, mut rows) = fixture();
    rows.reverse();
    assert_eq!(validate(CAPTURE, CANDIDATE, &specs, &rows), Ok(()));
    for changed in [
        Capture {
            elf_sha256: [0x43; 32],
            ..CAPTURE
        },
        Capture { boot: 8, ..CAPTURE },
        Capture {
            sample: 3,
            ..CAPTURE
        },
        Capture {
            inherited_root: 0x3000,
            ..CAPTURE
        },
    ] {
        let mut stale = rows.clone();
        for row in &mut stale {
            row.capture = changed;
        }
        assert_eq!(
            validate(CAPTURE, CANDIDATE, &specs, &stale),
            Err(Reject::Identity)
        );
        for i in 0..rows.len() {
            let mut mixed = rows.clone();
            mixed[i].capture = changed;
            assert_eq!(
                validate(CAPTURE, CANDIDATE, &specs, &mixed),
                Err(Reject::Identity)
            );
        }
    }
}

#[test]
fn agreement_without_an_identity_is_rejected() {
    // QEMU reports an all-zero UUID for every boot started without one, so two
    // unlabelled boots agree with each other. That must not count as a match.
    let (specs, rows) = fixture();
    for missing in [
        Capture {
            elf_sha256: [0; 32],
            ..CAPTURE
        },
        Capture { boot: 0, ..CAPTURE },
        Capture {
            sample: 0,
            ..CAPTURE
        },
        Capture {
            inherited_root: 0,
            ..CAPTURE
        },
    ] {
        let mut same = rows.clone();
        for row in &mut same {
            row.capture = missing;
            if row.root == CAPTURE.inherited_root {
                row.root = missing.inherited_root;
            }
        }
        assert_eq!(
            validate(missing, CANDIDATE, &specs, &same),
            Err(Reject::Identity)
        );
    }
}

#[test]
fn a_difference_in_any_identity_bit_is_rejected() {
    let (specs, rows) = fixture();
    for bit in 0..512 {
        let mut other = CAPTURE;
        match bit {
            0..256 => other.elf_sha256[bit / 8] ^= 1 << (bit % 8),
            256..384 => other.boot ^= 1 << (bit - 256),
            384..448 => other.sample ^= 1 << (bit - 384),
            _ => other.inherited_root ^= 1 << (bit - 448),
        }
        let mut mixed = rows.clone();
        mixed[0].capture = other;
        assert_eq!(
            validate(CAPTURE, CANDIDATE, &specs, &mixed),
            Err(Reject::Identity),
            "identity bit {bit}"
        );
    }
}

#[test]
fn moved_reordered_and_extra_observations_are_rejected() {
    let (specs, rows) = fixture();
    let check = |r: &[Observation]| validate(CAPTURE, CANDIDATE, &specs, r);
    for i in 0..rows.len() {
        let mut bad = rows.clone();
        bad[i].extent.start += PAGE;
        assert_eq!(check(&bad), Err(Reject::Extent));
        bad[i] = rows[i].clone();
        bad.push(rows[i].clone());
        assert_eq!(check(&bad), Err(Reject::Inventory));
        bad.pop();
        if rows[i].extent.frames.len() > 1 {
            bad[i].extent.frames.reverse();
            assert_eq!(check(&bad), Err(Reject::Backing));
        }
    }
}

#[test]
fn every_root_and_role_requires_exactly_one_complete_observation() {
    let (specs, rows) = fixture();
    let check = |r: &[Observation]| validate(CAPTURE, CANDIDATE, &specs, r);
    for i in 0..rows.len() {
        let mut bad = rows.clone();
        bad.remove(i);
        assert_eq!(check(&bad), Err(Reject::Inventory));
        let mut bad = rows.clone();
        bad[i] = rows[i ^ 1].clone();
        assert_eq!(check(&bad), Err(Reject::Inventory));
        bad[i] = rows[i].clone();
        bad[i].root = 0x7000;
        assert_eq!(check(&bad), Err(Reject::Identity));
        bad[i] = rows[i].clone();
        bad[i].extent.frames[0] = 0x990000;
        assert_eq!(check(&bad), Err(Reject::Backing));
        bad[i] = rows[i].clone();
        bad[i].extent.bytes -= 1;
        assert_eq!(check(&bad), Err(Reject::Extent));
        bad[i] = rows[i].clone();
        bad[i].extent.frames.pop();
        assert_eq!(check(&bad), Err(Reject::Extent));
    }
}

#[test]
fn common_wrong_backing_and_malformed_expectations_fail() {
    let (mut specs, mut rows) = fixture();
    let ist = specs.iter().position(|e| e.role == "IST1").unwrap();
    for page in 0..5 {
        let mut wrong = rows.clone();
        for row in &mut wrong[2 * ist..2 * ist + 2] {
            row.extent.frames[page] = 0x990000;
        }
        assert_eq!(
            validate(CAPTURE, CANDIDATE, &specs, &wrong),
            Err(Reject::Backing)
        );
    }
    specs[ist].frames.pop();
    for row in &mut rows[2 * ist..2 * ist + 2] {
        row.extent.frames.pop();
    }
    assert_eq!(
        validate(CAPTURE, CANDIDATE, &specs, &rows),
        Err(Reject::Extent)
    );
}

#[test]
fn invalid_identity_or_extent_cannot_be_accepted_by_agreement() {
    let (specs, rows) = fixture();
    for candidate in [0, 0x9001, 1 << 52, CAPTURE.inherited_root] {
        let mut bad = rows.clone();
        for row in bad.iter_mut().skip(1).step_by(2) {
            row.root = candidate;
        }
        assert_eq!(
            validate(CAPTURE, candidate, &specs, &bad),
            Err(Reject::Identity)
        );
    }
    for (start, bytes, frame) in [
        (0x1000, 0, PAGE),
        (u64::MAX, 2, PAGE),
        (0x0000_8000_0000_0000, PAGE, PAGE),
        (0x1000, PAGE, 0),
        (0x1000, PAGE, PAGE + 1),
        (0x1000, PAGE, 1 << 52),
    ] {
        let mut bad = specs.clone();
        let mut matching = rows.clone();
        bad[0] = Extent {
            role: ROLES[0],
            start,
            bytes,
            frames: vec![frame],
        };
        for row in &mut matching[..2] {
            row.extent = bad[0].clone();
        }
        assert_eq!(
            validate(CAPTURE, CANDIDATE, &bad, &matching),
            Err(Reject::Extent)
        );
    }
}
