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
    // The proof indices below represent all indices for the verified capacities.
    #[cfg(kani)]
    assert!(N <= 256 && M <= 256);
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
    // Pool arithmetic precedes the capacity and registry checks. In the high
    // fixture the exclusive end is the last aligned u64 address, so requesting
    // even one extra page crosses the u64 limit; the low fixture cannot overflow.
    let expected_error = if N == 0 || N > 32 {
        Some(LedgerError::InvalidCapacity)
    } else if N as u64 > pages {
        let reason = if high {
            ReservationError::AddressOverflow
        } else {
            ReservationError::InsufficientFrames
        };
        Some(LedgerError::BackingReservation(TransactionError::Pool(
            reason,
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
            #[cfg(not(kani))]
            {
                assert_eq!(ledger.available_count(), N);
                assert_eq!(ledger.quarantined_count(), 0);
                for index in 0..N {
                    assert_slot(&ledger, backing.start, index);
                }
            }
            // A universal symbolic index checks every in-range slot without
            // expanding a second loop through the ledger.
            #[cfg(kani)]
            {
                let index = usize::from(kani::any::<u8>());
                if index < N {
                    assert_slot(&ledger, backing.start, index);
                }
            }
            assert_eq!(ledger.smoke_slot(N), None);
            // The ledger leaves scope here. Its backing must remain recorded.
            (N as u64, Some(backing))
        }
    };

    assert_eq!(frames.reservation(0), Some(boot));
    assert_eq!(frames.reservation(1), retained);
    #[cfg(not(kani))]
    for index in 2..M {
        assert_eq!(frames.reservation(index), None);
    }
    #[cfg(kani)]
    if M > 2 {
        let index = usize::from(kani::any::<u8>());
        if index >= 2 && index < M {
            assert_eq!(frames.reservation(index), None);
        }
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

fn assert_slot<const N: usize>(ledger: &FrameLedger<N>, start: u64, index: usize) {
    let address = start + index as u64 * PAGE_BYTES;
    // Compare the diagnostic bytes directly rather than invoking tuple/str
    // equality; the expected physical address, generation, state and owner
    // remain identical to the original contract.
    let matches = match ledger.smoke_slot(index) {
        Some((physical, generation, status, owner)) => {
            physical == address
                && generation == 0
                && status.as_bytes() == b"available"
                && owner == 0
        }
        None => false,
    };
    assert!(matches, "ledger slot must match reserved backing");
}

#[cfg(kani)]
mod verification {
    use super::check_constructor;

    fn fixture() -> (u8, bool) {
        let available: u8 = kani::any();
        kani::assume(available <= 33);
        (available, kani::any())
    }

    // Partition the original 68 cases by address domain and admission outcome.
    // Every case still invokes the same constructor and checks the same contract.
    #[kani::proof]
    #[kani::unwind(10)]
    fn actual_eight_frame_smoke_constructor() {
        let available: u8 = kani::any();
        kani::assume(available >= 8 && available <= 33);
        kani::cover!(available == 8);
        kani::cover!(available == 33);
        check_constructor::<8, 16>(available, false);
    }

    #[kani::proof]
    #[kani::unwind(10)]
    fn eight_frame_high_admission() {
        let available: u8 = kani::any();
        kani::assume(available >= 8 && available <= 33);
        kani::cover!(available == 8);
        kani::cover!(available == 33);
        check_constructor::<8, 16>(available, true);
    }

    #[kani::proof]
    #[kani::unwind(10)]
    fn eight_frame_low_exhaustion() {
        let available: u8 = kani::any();
        kani::assume(available < 8);
        kani::cover!(available == 0);
        kani::cover!(available == 7);
        check_constructor::<8, 16>(available, false);
    }

    #[kani::proof]
    #[kani::unwind(10)]
    fn eight_frame_high_overflow() {
        let available: u8 = kani::any();
        kani::assume(available < 8);
        kani::cover!(available == 0);
        kani::cover!(available == 7);
        check_constructor::<8, 16>(available, true);
    }

    #[kani::proof]
    // Kani still expands the nine-byte comparison through memcmp. Retain the
    // previously passing unwind budget; unwinding assertions remain enabled.
    #[kani::unwind(12)]
    fn minimum_valid_capacity() {
        let (available, high) = fixture();
        check_constructor::<1, 3>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(5)]
    fn zero_capacity_is_atomic() {
        let (available, high) = fixture();
        check_constructor::<0, 3>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(5)]
    fn oversized_capacity_is_atomic() {
        let (available, high) = fixture();
        check_constructor::<33, 3>(available, high);
    }

    #[kani::proof]
    #[kani::unwind(10)]
    fn full_registry_is_atomic() {
        let (available, high) = fixture();
        kani::cover!(available >= 8 && high);
        check_constructor::<8, 1>(available, high);
    }
}

// Run one concrete case per process because the real boot permit is one-shot.
#[cfg(not(kani))]
fn main() {
    let args: Vec<String> = std::env::args().collect();
    assert_eq!(args.len(), 4, "usage: harness CASE AVAILABLE low|high");
    let available = args[2].parse::<u8>().unwrap();
    let high = match args[3].as_str() {
        "low" => false,
        "high" => true,
        _ => panic!("invalid address domain"),
    };
    match args[1].as_str() {
        "eight" => check_constructor::<8, 16>(available, high),
        "min" => check_constructor::<1, 3>(available, high),
        "max" => check_constructor::<32, 3>(available, high),
        "zero" => check_constructor::<0, 3>(available, high),
        "oversized" => check_constructor::<33, 3>(available, high),
        "full" => check_constructor::<8, 1>(available, high),
        _ => panic!("invalid case"),
    }
}

#[cfg(kani)]
fn main() {}
