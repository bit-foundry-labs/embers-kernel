//! Bounded Kani checks of the production transactional frame allocator.
//! No physical-memory access, kernel hardware change, or replacement model.
//! Run from repository root: kani rust-kernel/research/kani_transactional_allocator.rs
#![allow(dead_code)]
// Standalone Kani may compile without the usual Cargo extern prelude.
extern crate core;

#[path = "../src/frame_registry.rs"]
mod frame_registry;
#[path = "../src/memory.rs"]
mod memory;

#[cfg(kani)]
mod verification {
    use super::frame_registry::{
        FrameReservation, RegistryError, TransactionError, TransactionalFrameAllocator,
    };
    use super::memory::{
        claim_boot_pool_permit, select_boot_pool, Region, ReservationError, MIN_PHYSICAL_ADDRESS,
        PAGE_BYTES, USABLE_KIND,
    };

    const BASE: u64 = MIN_PHYSICAL_ADDRESS;
    const POOL_PAGES: u64 = 8;

    // Use the real one-shot boot permit and production pool constructor.
    // In this harness the region is *assumed* eligible and wholly available;
    // no actual Limine response, mapping, or physical access is verified.
    fn allocator<const N: usize>() -> TransactionalFrameAllocator<N> {
        allocator_at(BASE)
    }

    fn allocator_at<const N: usize>(base: u64) -> TransactionalFrameAllocator<N> {
        let permit = claim_boot_pool_permit().unwrap();
        let pool = select_boot_pool(
            permit,
            &[Region {
                base,
                length: POOL_PAGES * PAGE_BYTES,
                kind: USABLE_KIND,
            }],
            1,
        )
        .unwrap();
        TransactionalFrameAllocator::<N>::with_boot_reservation(pool).unwrap()
    }

    fn initial_reservation() -> FrameReservation {
        FrameReservation {
            start: BASE,
            pages: 2,
            owner: 1,
        }
    }

    // Compare the selector with a page-index oracle on two aligned spans.
    // The second span is one page and may be usable or bootloader-reclaimable.
    #[kani::proof]
    fn conflicting_map_cannot_issue_a_pool_or_restore_the_permit() {
        use super::memory::{MapError, BOOTLOADER_RECLAIMABLE_KIND};

        let offset: u8 = kani::any();
        kani::assume(offset <= 9);
        let reversed: bool = kani::any();
        let reclaimable: bool = kani::any();
        let primary = Region {
            base: BASE,
            length: POOL_PAGES * PAGE_BYTES,
            kind: USABLE_KIND,
        };
        let probe = Region {
            base: BASE + u64::from(offset) * PAGE_BYTES,
            length: PAGE_BYTES,
            kind: if reclaimable {
                BOOTLOADER_RECLAIMABLE_KIND
            } else {
                USABLE_KIND
            },
        };
        let map = if reversed {
            [probe, primary]
        } else {
            [primary, probe]
        };

        let permit = claim_boot_pool_permit().unwrap();
        assert!(claim_boot_pool_permit().is_none());
        let selected = select_boot_pool(permit, &map, 1);
        if u64::from(offset) < POOL_PAGES {
            assert!(matches!(selected, Err(MapError::OverlappingRegions)));
            kani::cover!(offset == 0 && !reclaimable);
            kani::cover!(offset == 7 && reclaimable && reversed);
        } else {
            let pool = selected.unwrap();
            assert_eq!(pool.remaining(), POOL_PAGES);
            let frames = TransactionalFrameAllocator::<1>::with_boot_reservation(pool).unwrap();
            assert_eq!(frames.reservation(0), Some(initial_reservation()));
            assert_eq!(frames.remaining_pages(), POOL_PAGES - 2);
            kani::cover!(offset == 8 && reversed && !reclaimable);
            kani::cover!(offset == 9 && reclaimable);
        }
        assert!(claim_boot_pool_permit().is_none());
    }

    #[kani::proof]
    fn rejection_preserves_pool_and_every_exposed_slot() {
        let mut frames = allocator::<2>();
        let before_pages = frames.remaining_pages();
        let before_first = frames.reservation(0);
        let before_second = frames.reservation(1);
        let pages: u8 = kani::any();
        let owner: u8 = kani::any();
        kani::assume(pages <= 10);
        kani::assume(owner <= 2);

        let result = frames.reserve(u64::from(pages), u32::from(owner));

        kani::cover!(result.is_ok());
        kani::cover!(matches!(
            result,
            Err(TransactionError::Pool(ReservationError::ZeroPages))
        ));
        kani::cover!(matches!(
            result,
            Err(TransactionError::Pool(ReservationError::InsufficientFrames))
        ));
        kani::cover!(matches!(
            result,
            Err(TransactionError::Registry(RegistryError::InvalidOwner))
        ));
        if result.is_err() {
            assert_eq!(frames.remaining_pages(), before_pages);
            assert_eq!(frames.reservation(0), before_first);
            assert_eq!(frames.reservation(1), before_second);
            assert_eq!(frames.reservation(0), Some(initial_reservation()));
        }
    }

    #[kani::proof]
    fn accepted_reservation_consumes_exact_number_of_frames() {
        let mut frames = allocator::<2>();
        let initial = frames.reservation(0).unwrap();
        let remaining_before = frames.remaining_pages();
        let pages: u8 = kani::any();
        let owner: u8 = kani::any();
        kani::assume(pages >= 1 && pages <= 6);
        kani::assume(owner >= 1 && owner <= 2);

        let record = frames.reserve(u64::from(pages), u32::from(owner)).unwrap();
        // Show the largest admitted run and second owner are reachable.
        kani::cover!(record.pages == 6 && record.owner == 2);

        assert_eq!(initial, initial_reservation());
        assert_eq!(remaining_before, POOL_PAGES - initial.pages);
        assert_eq!(
            frames.remaining_pages(),
            remaining_before - u64::from(pages)
        );
        assert_eq!(record.start, BASE + initial.pages * PAGE_BYTES);
        assert_eq!(record.pages, u64::from(pages));
        assert_eq!(record.owner, u32::from(owner));
        assert_eq!(frames.reservation(0), Some(initial));
        assert_eq!(frames.reservation(1), Some(record));
        assert!(record.start + record.pages * PAGE_BYTES <= BASE + POOL_PAGES * PAGE_BYTES);
    }

    #[kani::proof]
    fn full_registry_rejects_after_pool_preflight_without_consumption() {
        // The initial two-page boot reservation fills the only registry slot.
        // A requested run of 1..6 pages passes the pool preview.
        let mut frames = allocator::<1>();
        let initial = frames.reservation(0);
        let remaining_before = frames.remaining_pages();
        let pages: u8 = kani::any();
        kani::assume(pages >= 1 && pages <= 6);

        let result = frames.reserve(u64::from(pages), 2);
        kani::cover!(matches!(
            result,
            Err(TransactionError::Registry(RegistryError::CapacityExhausted))
        ));
        assert_eq!(
            result,
            Err(TransactionError::Registry(RegistryError::CapacityExhausted))
        );
        assert_eq!(frames.remaining_pages(), remaining_before);
        assert_eq!(frames.reservation(0), initial);
        assert_eq!(frames.reservation(1), None);
    }

    // Each harness uses a separate one-shot permit and the same full-width
    // contract, including classification and rollback at the high boundary.
    #[kani::proof]
    fn full_width_page_count_cannot_consume_frames_on_rejection() {
        check_full_width(BASE);
    }

    #[kani::proof]
    fn high_full_width_page_count_has_same_error_precedence() {
        let high = (u64::MAX & !(PAGE_BYTES - 1)) - POOL_PAGES * PAGE_BYTES;
        check_full_width(high);
    }

    fn check_full_width(base: u64) {
        // Symbolic 64-bit count includes multiplication-overflow cases.
        let mut frames = allocator_at::<2>(base);
        let before_pages = frames.remaining_pages();
        let before_first = frames.reservation(0);
        let before_second = frames.reservation(1);
        let pages: u64 = kani::any();

        // Derive capacity from the fixture independently of allocator state.
        let available = POOL_PAGES - initial_reservation().pages;
        assert_eq!(before_pages, available);
        let result = frames.reserve(pages, 1);
        let expected = if pages == 0 {
            Err(TransactionError::Pool(ReservationError::ZeroPages))
        } else if pages > u64::MAX / PAGE_BYTES {
            Err(TransactionError::Pool(ReservationError::AddressOverflow))
        } else if pages > available {
            Err(TransactionError::Pool(ReservationError::InsufficientFrames))
        } else {
            Ok(FrameReservation {
                start: base + 2 * PAGE_BYTES,
                pages,
                owner: 1,
            })
        };
        assert_eq!(result, expected);
        kani::cover!(pages == 0 && result.is_err());
        kani::cover!(pages == available && result.is_ok());
        kani::cover!(pages == available + 1 && result.is_err());
        kani::cover!(pages == u64::MAX && result.is_err());
        kani::cover!(matches!(
            result,
            Err(TransactionError::Pool(ReservationError::AddressOverflow))
        ));
        if result.is_err() {
            assert_eq!(frames.remaining_pages(), before_pages);
            assert_eq!(frames.reservation(0), before_first);
            assert_eq!(frames.reservation(1), before_second);
        } else {
            assert_eq!(frames.remaining_pages(), available - pages);
            assert_eq!(frames.reservation(0), before_first);
            assert_eq!(frames.reservation(1), result.ok());
        }
    }
}

fn main() {}
