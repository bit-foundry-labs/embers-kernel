// Exercises the no_std-compatible range registry and existing page size.
#[path = "../src/frame_registry.rs"]
mod frame_registry;
#[path = "../src/kernel_state.rs"]
mod kernel_state;
#[path = "../src/memory.rs"]
mod memory;

// Host storage stands in for a separately mapped destination. Joining the
// producer ends its stack lifetime. It does not emulate an RSP or CR3 switch,
// prove stack unmapping, or grant permission to reuse bootloader storage.
#[test]
fn boot_state_outlives_producer_without_allocating_bootstrap_frames() {
    use frame_registry::{TransactionError, TransactionalFrameAllocator};
    use kernel_state::KernelState;
    use memory::{
        choose_pool, BootMapSnapshot, Region, ReservationError, BOOTLOADER_RECLAIMABLE_KIND,
        MAX_BOOT_REGIONS, MIN_PHYSICAL_ADDRESS, PAGE_BYTES, REQUIRED_BOOT_PAGES, USABLE_KIND,
    };
    use std::sync::OnceLock;

    for offset in [0, 16, PAGE_BYTES - 16] {
        let usable = Region {
            base: MIN_PHYSICAL_ADDRESS,
            length: REQUIRED_BOOT_PAGES * PAGE_BYTES,
            kind: USABLE_KIND,
        };
        let pages = 16 + u64::from(offset != 0);
        let stack = Region {
            base: usable.base + usable.length,
            length: pages * PAGE_BYTES,
            kind: BOOTLOADER_RECLAIMABLE_KIND,
        };
        let mut destination = Box::new(OnceLock::<KernelState<16>>::new());
        std::thread::scope(|scope| {
            let slot = destination.as_ref();
            scope.spawn(move || {
                let mut entries = [Region::EMPTY; MAX_BOOT_REGIONS];
                entries[..2].copy_from_slice(&[usable, stack]);
                let map = BootMapSnapshot::from_copied_entries(entries, 2).unwrap();
                let pool = choose_pool(map.regions(), REQUIRED_BOOT_PAGES).unwrap();
                let span = pool.preview_contiguous(pool.remaining()).unwrap();
                assert_eq!(
                    span.bootstrap_pages_outside_pool(map.regions(), stack.base + offset),
                    Some(pages)
                );
                let frames = TransactionalFrameAllocator::with_boot_reservation(pool).unwrap();
                let mut state = KernelState::new(frames, map);
                // A non-default cursor distinguishes a move from reinitialization.
                state.reserve(3, 2).unwrap();
                assert!(slot.set(state).is_ok());
            });
        });

        // Only the destination survives. Check both records and the next
        // allocation, including rejection of a one-page overrun into the stack.
        let state = destination.get_mut().unwrap();
        assert_eq!(state.boot_regions(), &[usable, stack]);
        let boot = state.reservation(0).unwrap();
        let extra = state.reservation(1).unwrap();
        assert_eq!((boot.start, boot.pages, boot.owner), (usable.base, 2, 1));
        assert_eq!(extra.start, usable.base + 2 * PAGE_BYTES);
        assert_eq!((extra.pages, extra.owner), (3, 2));
        let remaining = REQUIRED_BOOT_PAGES - 5;
        let exhausted = Err(TransactionError::Pool(ReservationError::InsufficientFrames));
        assert_eq!(state.reserve(remaining + 1, 3), exhausted);
        assert_eq!(state.reservation(2), None);
        let tail = state.reserve(remaining, 3).unwrap();
        assert_eq!(tail.start, usable.base + 5 * PAGE_BYTES);
        assert_eq!(tail.start + tail.pages * PAGE_BYTES, stack.base);
        assert_eq!(state.reserve(1, 4), exhausted);
        assert_eq!(state.reservation(3), None);
        assert_eq!(state.reservation(0), Some(boot));
        assert_eq!(state.reservation(1), Some(extra));
        assert_eq!(state.reservation(2), Some(tail));
        assert_eq!(state.boot_regions(), &[usable, stack]);
    }
}
