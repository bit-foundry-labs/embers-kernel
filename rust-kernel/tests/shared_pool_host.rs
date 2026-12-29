//! Host-only shared-pool accounting. Addresses are never dereferenced.
//! Run with make rust-frame-registry-test from the repository root.
#![forbid(unsafe_code)]

#[path = "../src/frame_ledger.rs"]
mod frame_ledger;
#[path = "../src/frame_registry.rs"]
mod frame_registry;
#[path = "../src/memory.rs"]
mod memory;

use frame_ledger::{FrameLedger, LedgerError, OwnerId, SMOKE_BACKING_OWNER};
use frame_registry::{
    FrameRegistry, FrameReservation, RegistryError, TransactionError, TransactionalFrameAllocator,
};
use memory::{choose_pool, Region, ReservationError, PAGE_BYTES, USABLE_KIND};

const BASE: u64 = 0x200000;
type Allocator = TransactionalFrameAllocator<3>;

fn boot(pages: u64) -> Allocator {
    let region = Region {
        base: BASE,
        length: pages * PAGE_BYTES,
        kind: USABLE_KIND,
    };
    let pool = choose_pool(&[region], 1).unwrap();
    let allocator = Allocator::with_boot_reservation(pool).unwrap();
    assert_eq!(allocator.remaining_pages(), pages - 2);
    assert_eq!(allocator.reservation(0), Some(boot_record()));
    allocator
}

fn boot_record() -> FrameReservation {
    FrameReservation {
        start: BASE,
        pages: 2,
        owner: 1,
    }
}

fn backing_record() -> FrameReservation {
    FrameReservation {
        start: BASE + 2 * PAGE_BYTES,
        pages: 8,
        owner: SMOKE_BACKING_OWNER,
    }
}

#[test]
fn smoke_observation_reflects_actual_slots_before_and_after_quarantine() {
    let mut allocator = boot(16);
    let mut ledger = FrameLedger::<8>::from_allocator(&mut allocator).unwrap();
    let owner = OwnerId::new(2).unwrap();
    let first = ledger.acquire(owner).unwrap();
    assert_eq!(
        ledger.smoke_slot(0),
        Some((BASE + 2 * PAGE_BYTES, 1, "owned", 2))
    );
    ledger.quarantine(first, owner).unwrap();
    assert_eq!(
        ledger.smoke_slot(0),
        Some((BASE + 2 * PAGE_BYTES, 1, "quarantined", 0))
    );
    assert_eq!(
        ledger.smoke_slot(7),
        Some((BASE + 9 * PAGE_BYTES, 0, "available", 0))
    );
    assert_eq!(ledger.smoke_slot(8), None);
}

#[test]
fn every_quarantine_subset_preserves_the_shared_pool_partition() {
    let owner = OwnerId::new(2).unwrap();
    for mask in 0..=u8::MAX {
        let mut allocator = boot(16);
        let mut ledger = FrameLedger::<8>::from_allocator(&mut allocator).unwrap();
        assert_eq!(allocator.remaining_pages(), 6);
        // The backing record persists even when individual slot states change.
        assert_eq!(allocator.reservation(1), Some(backing_record()));
        let tokens: [_; 8] = std::array::from_fn(|i| {
            let token = ledger.acquire(owner).unwrap();
            let address = BASE + (2 + i as u64) * PAGE_BYTES;
            assert_eq!(ledger.physical_address(token, owner), Ok(address));
            if mask & (1 << i) != 0 {
                ledger.quarantine(token, owner).unwrap();
            }
            token
        });

        assert_eq!(
            allocator.reserve(7, 4),
            Err(TransactionError::Pool(ReservationError::InsufficientFrames))
        );
        assert_eq!(allocator.remaining_pages(), 6);
        assert_eq!(allocator.reservation(1), Some(backing_record()));
        let tail = FrameReservation {
            start: BASE + 10 * PAGE_BYTES,
            pages: 6,
            owner: 4,
        };
        assert_eq!(allocator.reserve(6, 4), Ok(tail));
        assert_eq!(allocator.remaining_pages(), 0);
        assert_eq!(allocator.reservation(0), Some(boot_record()));
        assert_eq!(allocator.reservation(1), Some(backing_record()));
        assert_eq!(allocator.reservation(2), Some(tail));

        assert_eq!(ledger.acquire(owner), Err(LedgerError::Exhausted));
        assert_eq!(ledger.quarantined_count(), mask.count_ones() as usize);
        for (i, token) in tokens.into_iter().enumerate() {
            let expected = if mask & (1 << i) != 0 {
                Err(LedgerError::Quarantined)
            } else {
                Ok(BASE + (2 + i as u64) * PAGE_BYTES)
            };
            assert_eq!(
                ledger.physical_address(token, owner),
                expected,
                "mask={mask} slot={i}"
            );
        }
    }
}

#[test]
fn failed_ledger_construction_leaves_the_entire_tail_reservable() {
    for remaining in 1..8 {
        let mut allocator = boot(2 + remaining);
        assert!(matches!(
            FrameLedger::<8>::from_allocator(&mut allocator),
            Err(LedgerError::BackingReservation(TransactionError::Pool(
                ReservationError::InsufficientFrames
            )))
        ));
        assert_eq!(allocator.remaining_pages(), remaining);
        assert_eq!(allocator.reservation(0), Some(boot_record()));
        assert_eq!(allocator.reservation(1), None);
        let tail = allocator.reserve(remaining, 3).unwrap();
        assert_eq!(tail.start, BASE + 2 * PAGE_BYTES);
        assert_eq!(tail.pages, remaining);
        assert_eq!(allocator.remaining_pages(), 0);
    }
}

#[test]
fn dropping_smoke_ledger_retains_backing_and_never_reissues_its_frames() {
    let mut allocator = boot(16);
    {
        let mut ledger = FrameLedger::<8>::from_allocator(&mut allocator).unwrap();
        let owner = OwnerId::new(1).unwrap();
        let token = ledger.acquire(owner).unwrap();
        ledger.quarantine(token, owner).unwrap();
    }
    assert_eq!(allocator.reservation(1), Some(backing_record()));
    assert_eq!(allocator.remaining_pages(), 6);
    let next = allocator.reserve(6, 4).unwrap();
    assert_eq!(next.start, BASE + 10 * PAGE_BYTES);
    assert_eq!(allocator.reservation(1), Some(backing_record()));
    assert_eq!(allocator.remaining_pages(), 0);
}

#[test]
fn invalid_smoke_capacity_and_full_registry_leave_pool_unchanged() {
    let mut allocator = boot(64);
    assert!(matches!(
        FrameLedger::<0>::from_allocator(&mut allocator),
        Err(LedgerError::InvalidCapacity)
    ));
    assert!(matches!(
        FrameLedger::<33>::from_allocator(&mut allocator),
        Err(LedgerError::InvalidCapacity)
    ));
    assert_eq!(allocator.remaining_pages(), 62);
    assert_eq!(allocator.reservation(1), None);
    let first = allocator.reserve(1, 4).unwrap();
    let second = allocator.reserve(1, 5).unwrap();
    assert!(matches!(
        FrameLedger::<8>::from_allocator(&mut allocator),
        Err(LedgerError::BackingReservation(TransactionError::Registry(
            RegistryError::CapacityExhausted
        )))
    ));
    assert_eq!(allocator.remaining_pages(), 60);
    assert_eq!(allocator.reservation(0), Some(boot_record()));
    assert_eq!(allocator.reservation(1), Some(first));
    assert_eq!(allocator.reservation(2), Some(second));
}

#[test]
fn separate_smoke_ledgers_receive_distinct_registered_backing() {
    let mut allocator = boot(18);
    let mut first = FrameLedger::<8>::from_allocator(&mut allocator).unwrap();
    let mut second = FrameLedger::<8>::from_allocator(&mut allocator).unwrap();
    let owner = OwnerId::new(2).unwrap();
    let a = first.acquire(owner).unwrap();
    let b = second.acquire(owner).unwrap();
    assert_eq!(first.physical_address(a, owner), Ok(BASE + 2 * PAGE_BYTES));
    assert_eq!(
        second.physical_address(b, owner),
        Ok(BASE + 10 * PAGE_BYTES)
    );
    assert_eq!(
        second.physical_address(a, owner),
        Err(LedgerError::InvalidToken)
    );
    assert_eq!(allocator.reservation(1), Some(backing_record()));
    assert_eq!(
        allocator.reservation(2).unwrap().start,
        BASE + 10 * PAGE_BYTES
    );
    assert_eq!(allocator.remaining_pages(), 0);
}

// Negative control for #110. Only the host selector can deliberately issue
// independent pools from conflicting maps. The audit observes claims after
// issuance and cannot prevent a conflict or authorize any physical access.
#[test]
fn shared_audit_detects_duplicate_issuance_by_independent_test_pools() {
    let owner = OwnerId::new(2).unwrap();
    let mut allocator = boot(16);
    let mut ledger = FrameLedger::<8>::from_allocator(&mut allocator).unwrap();
    let addresses: [u64; 8] = std::array::from_fn(|_| {
        let token = ledger.acquire(owner).unwrap();
        ledger.physical_address(token, owner).unwrap()
    });
    let span = FrameReservation {
        start: addresses[0],
        pages: 8,
        owner: 2,
    };
    for (i, address) in addresses.iter().enumerate() {
        assert_eq!(*address, span.start + i as u64 * PAGE_BYTES);
    }

    // Sweep both sides of the ledger, including adjacency and a one-page gap.
    // Only the ledger extent is audited here, not the original boot record.
    for offset in -9_i64..=9 {
        let start = span
            .start
            .checked_add_signed(offset * PAGE_BYTES as i64)
            .unwrap();
        for pages in 1..=8 {
            let region = Region {
                base: start,
                length: pages * PAGE_BYTES,
                kind: USABLE_KIND,
            };
            // Compare individual frame numbers independently of registry range math.
            let overlaps = (0..pages).any(|i| addresses.contains(&(start + i * PAGE_BYTES)));
            for claimant in [2, 3] {
                let mut other = Allocator::new(choose_pool(&[region], 1).unwrap());
                let claim = other.reserve(pages, claimant).unwrap();
                assert_eq!(
                    (claim.start, claim.pages, claim.owner),
                    (start, pages, claimant)
                );
                assert_eq!(other.remaining_pages(), 0);
                for (first, second) in [(span, claim), (claim, span)] {
                    let mut audit = FrameRegistry::<2>::new();
                    let insert = |registry: &mut FrameRegistry<2>, r: FrameReservation| {
                        registry.reserve(r.start, r.pages, r.owner)
                    };
                    assert_eq!(insert(&mut audit, first), Ok(first));
                    let result = insert(&mut audit, second);
                    if overlaps {
                        assert_eq!(result, Err(RegistryError::Overlap));
                        assert_eq!(audit.count(), 1);
                        assert_eq!(audit.entry(1), None);
                    } else {
                        assert_eq!(result, Ok(second));
                        assert_eq!(audit.count(), 2);
                        assert_eq!(audit.entry(1), Some(second));
                    }
                    assert_eq!(audit.entry(0), Some(first));
                }
            }
        }
    }
}
