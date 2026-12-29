//! Bounded verification of the actual feature-gated smoke ledger constructor.
//! The assumed eligible map and all addresses are numeric; no physical access.
#![allow(dead_code)]
extern crate core;

#[path = "../src/frame_ledger.rs"]
mod frame_ledger;
#[path = "../src/frame_registry.rs"]
mod frame_registry;
#[path = "../src/memory.rs"]
mod memory;

use frame_ledger::{FrameLedger, LedgerError};
use frame_registry::{
    FrameReservation, RegistryError, TransactionError, TransactionalFrameAllocator,
};
use memory::{
    claim_boot_pool_permit, select_boot_pool, Region, ReservationError, MIN_PHYSICAL_ADDRESS,
    PAGE_BYTES, USABLE_KIND,
};

// Each invocation consumes the real one-shot boot permit. The map is synthetic;
// high selects an aligned exclusive end just below the u64 address limit.
fn check_constructor<const N: usize, const M: usize>(available: u8, high: bool) {
    assert!(available <= 33 && M >= 1);
    let pages = u64::from(available);
    let length = (pages + 2) * PAGE_BYTES;
    let base = if high {
        (u64::MAX & !(PAGE_BYTES - 1)) - length
    } else {
        MIN_PHYSICAL_ADDRESS
    };
    let pool = select_boot_pool(
        claim_boot_pool_permit().unwrap(),
        &[Region {
            base,
            length,
            kind: USABLE_KIND,
        }],
        1,
    )
    .unwrap();
    let mut frames = TransactionalFrameAllocator::<M>::with_boot_reservation(pool).unwrap();
    let boot = FrameReservation {
        start: base,
        pages: 2,
        owner: 1,
    };
    assert_eq!(frames.reservation(0), Some(boot));
    assert_eq!(frames.remaining_pages(), pages);

    // Derive expected behavior from the fixture and contract, not the result.
    // Pool exhaustion precedes registry exhaustion in the transactional API.
    let expected_error = if N == 0 || N > 32 {
        Some(LedgerError::InvalidCapacity)
    } else if N as u64 > pages {
        Some(LedgerError::BackingReservation(TransactionError::Pool(
            ReservationError::InsufficientFrames,
        )))
    } else if M == 1 {
        Some(LedgerError::BackingReservation(TransactionError::Registry(
            RegistryError::CapacityExhausted,
        )))
    } else {
        None
    };

    let (consumed, retained) = match FrameLedger::<N>::from_allocator(&mut frames) {
        Err(error) => {
            assert_eq!(Some(error), expected_error);
            assert!(expected_error.is_some());
            (0, None)
        }
        Ok(ledger) => {
            assert!(expected_error.is_none());
            let backing = FrameReservation {
                start: base + 2 * PAGE_BYTES,
                pages: N as u64,
                owner: 3,
            };
            assert_eq!(frames.reservation(1), Some(backing));
            assert_eq!(ledger.available_count(), N);
            assert_eq!(ledger.quarantined_count(), 0);
            for index in 0..N {
                let address = backing.start + index as u64 * PAGE_BYTES;
                let expected = Some((address, 0, "available", 0));
                assert!(
                    ledger.smoke_slot(index) == expected,
                    "ledger slot must match reserved backing"
                );
            }
            assert_eq!(ledger.smoke_slot(N), None);
            // The ledger leaves scope here. Its backing must remain recorded.
            (N as u64, Some(backing))
        }
    };

    assert_eq!(frames.reservation(0), Some(boot));
    assert_eq!(frames.reservation(1), retained);
    for index in 2..M {
        assert_eq!(frames.reservation(index), None);
    }
    assert_eq!(frames.remaining_pages(), pages - consumed);

    // A later reservation must start at the true tail, including after an
    // unsuccessful constructor or a successful constructor whose ledger dropped.
    let tail_pages = pages - consumed;
    let next_slot = if retained.is_some() { 2 } else { 1 };
    if tail_pages > 0 && next_slot < M {
        let tail = frames.reserve(tail_pages, 4).unwrap();
        assert_eq!(tail.start, base + (2 + consumed) * PAGE_BYTES);
        assert_eq!(tail.pages, tail_pages);
        assert_eq!(frames.reservation(next_slot), Some(tail));
        assert_eq!(frames.remaining_pages(), 0);
    }
    assert_eq!(frames.reservation(0), Some(boot));
    if retained.is_some() {
        assert_eq!(frames.reservation(1), retained);
    }
}

#[cfg(kani)]
mod verification {
    use super::check_constructor;

    fn fixture() -> (u8, bool) {
        let available: u8 = kani::any();
        kani::assume(available <= 33);
        (available, kani::any())
    }

    #[kani::proof]
    #[kani::unwind(40)]
    fn actual_eight_frame_smoke_constructor() {
        let (available, high) = fixture();
        kani::cover!(available == 7 && high);
        kani::cover!(available == 8 && high);
        kani::cover!(available == 33 && !high);
        check_constructor::<8, 16>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(40)]
    fn minimum_valid_capacity() {
        let (available, high) = fixture();
        check_constructor::<1, 3>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(40)]
    fn maximum_valid_capacity() {
        let (available, high) = fixture();
        kani::cover!(available == 31 && high);
        kani::cover!(available == 32 && high);
        check_constructor::<32, 3>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(40)]
    fn zero_capacity_is_atomic() {
        let (available, high) = fixture();
        check_constructor::<0, 3>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(40)]
    fn oversized_capacity_is_atomic() {
        let (available, high) = fixture();
        check_constructor::<33, 3>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(40)]
    fn full_registry_is_atomic() {
        let (available, high) = fixture();
        kani::cover!(available >= 8 && high);
        check_constructor::<8, 1>(available, high);
    }
}

// Compile and run one real constructor case even without Kani.
fn main() {
    check_constructor::<8, 16>(8, false);
}
