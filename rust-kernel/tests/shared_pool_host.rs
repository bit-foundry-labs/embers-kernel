//! Host-only shared-pool accounting. Addresses are never dereferenced.
//! Run with make rust-frame-registry-test from the repository root.
#![forbid(unsafe_code)]

#[path = "../src/frame_ledger.rs"]
mod frame_ledger;
#[path = "../src/frame_registry.rs"]
mod frame_registry;
#[path = "../src/memory.rs"]
mod memory;

use frame_ledger::{FrameLedger, LedgerError, OwnerId};
use frame_registry::{FrameReservation, TransactionError, TransactionalFrameAllocator};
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

#[test]
fn every_quarantine_subset_preserves_the_shared_pool_partition() {
    let owner = OwnerId::new(2).unwrap();
    for mask in 0..=u8::MAX {
        let mut allocator = boot(16);
        let mut ledger = FrameLedger::<8>::from_pool(allocator.pool_mut()).unwrap();
        assert_eq!(allocator.remaining_pages(), 6);
        // Pool consumption does not insert the ledger's pages into the registry.
        assert_eq!(allocator.reservation(1), None);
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
            allocator.reserve(7, 3),
            Err(TransactionError::Pool(ReservationError::InsufficientFrames))
        );
        assert_eq!(allocator.remaining_pages(), 6);
        assert_eq!(allocator.reservation(1), None);
        let tail = FrameReservation {
            start: BASE + 10 * PAGE_BYTES,
            pages: 6,
            owner: 3,
        };
        assert_eq!(allocator.reserve(6, 3), Ok(tail));
        assert_eq!(allocator.remaining_pages(), 0);
        assert_eq!(allocator.reservation(0), Some(boot_record()));
        assert_eq!(allocator.reservation(1), Some(tail));
        assert_eq!(allocator.reservation(2), None);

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
            FrameLedger::<8>::from_pool(allocator.pool_mut()),
            Err(LedgerError::InsufficientFrames)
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
