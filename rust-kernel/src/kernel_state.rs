//! Bootstrap-owned kernel state. This is not global physical-memory authority.
use crate::frame_registry::{FrameReservation, TransactionError, TransactionalFrameAllocator};
use crate::memory::{BootMapSnapshot, Region};

pub struct KernelState<const N: usize> {
    frames: TransactionalFrameAllocator<N>,
    boot_map: BootMapSnapshot,
}

// Compile the proposed slot layout on both the host and the opt-in target.
// No instance is installed in the guest. OnceCell needs exclusive handoff
// between writers and is not a synchronization primitive for multiple CPUs.
#[cfg(any(test, feature = "transition-stack-smoke"))]
#[repr(C, align(4096))]
struct StatePage {
    slot: core::cell::OnceCell<KernelState<16>>,
}

#[cfg(any(test, feature = "transition-stack-smoke"))]
const _: () = {
    assert!(core::mem::size_of::<StatePage>() == crate::memory::PAGE_BYTES as usize);
    assert!(core::mem::align_of::<StatePage>() == crate::memory::PAGE_BYTES as usize);
};

impl<const N: usize> KernelState<N> {
    pub fn new(frames: TransactionalFrameAllocator<N>, boot_map: BootMapSnapshot) -> Self {
        Self { frames, boot_map }
    }

    /// Retained, copied Limine region metadata, not enforced resource authority.
    pub fn boot_regions(&self) -> &[Region] {
        self.boot_map.regions()
    }

    pub fn reservation(&self, index: usize) -> Option<FrameReservation> {
        self.frames.reservation(index)
    }

    #[allow(dead_code)]
    pub fn reserve(
        &mut self,
        pages: u64,
        owner: u32,
    ) -> Result<FrameReservation, TransactionError> {
        self.frames.reserve(pages, owner)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::memory::{choose_pool, Region, MIN_PHYSICAL_ADDRESS, PAGE_BYTES, USABLE_KIND};

    // Mirror the four stack pages and the unused fifth page in the feature
    // image. This is typed host storage, never a cast from a byte array.
    #[repr(C, align(4096))]
    struct HostProbe {
        stack: [u8; 4 * 4096],
        page: StatePage,
    }

    #[test]
    fn fifth_page_preserves_first_state_and_rejects_replacement() {
        use core::cell::OnceCell;
        use core::mem::{offset_of, size_of};

        assert_eq!(offset_of!(HostProbe, page), 4 * 4096);
        assert_eq!(size_of::<HostProbe>(), 5 * 4096);
        let mut probe = Box::new(HostProbe {
            stack: [0xa5; 4 * 4096],
            page: StatePage {
                slot: OnceCell::new(),
            },
        });
        assert!(probe.page.slot.get().is_none());

        // Lend the producer exclusive access. It exits before the consumer
        // borrows the slot. No lock or shared mutable static is involved.
        std::thread::scope(|scope| {
            let slot = &mut probe.page.slot;
            scope.spawn(move || {
                let mut state = fixture::<16>(MIN_PHYSICAL_ADDRESS);
                state.reserve(1, 7).unwrap();
                assert!(slot.set(state).is_ok());
            });
        });

        let other = MIN_PHYSICAL_ADDRESS + 8 * PAGE_BYTES;
        let Err(rejected) = probe.page.slot.set(fixture::<16>(other)) else {
            panic!("second initialization replaced the first state");
        };
        assert_eq!(rejected.reservation(0).unwrap().start, other);
        assert_eq!(rejected.reservation(1), None);

        let state = probe.page.slot.get_mut().unwrap();
        assert_eq!(state.boot_regions()[0].base, MIN_PHYSICAL_ADDRESS);
        assert_eq!(state.reservation(0).unwrap().start, MIN_PHYSICAL_ADDRESS);
        assert_eq!(state.reservation(1).unwrap().owner, 7);
        let last = state.reserve(1, 8).unwrap();
        assert_eq!(last.start, MIN_PHYSICAL_ADDRESS + 3 * PAGE_BYTES);
        assert_eq!(state.reservation(2), Some(last));
        assert!(probe.stack.iter().all(|&byte| byte == 0xa5));
    }

    fn initialize() -> KernelState<2> {
        fixture(MIN_PHYSICAL_ADDRESS)
    }

    fn fixture<const N: usize>(base: u64) -> KernelState<N> {
        let usable = Region {
            base,
            length: 4 * PAGE_BYTES,
            kind: USABLE_KIND,
        };
        let reserved = Region {
            base: 0x300000,
            length: PAGE_BYTES,
            kind: 1,
        };
        let pool = choose_pool(&[usable, reserved], 1).unwrap();
        let mut copied = [Region::EMPTY; crate::memory::MAX_BOOT_REGIONS];
        copied[0] = usable;
        copied[1] = reserved;
        let boot_map = BootMapSnapshot::from_copied_entries(copied, 2).unwrap();
        KernelState::new(
            TransactionalFrameAllocator::with_boot_reservation(pool).unwrap(),
            boot_map,
        )
    }

    // The unrestricted selector is test-only. Synthetic pools can overlap;
    // such a pool must never be treated as physical page-table authority.
    #[test]
    fn independently_constructed_pools_can_issue_the_same_frame() {
        let first = initialize().reservation(0).unwrap();
        let second = initialize().reservation(0).unwrap();
        assert_eq!(first.start, second.start);
    }

    #[test]
    fn copied_boot_memory_classifications_survive_state_move() {
        let state = initialize();
        assert_eq!(state.boot_regions().len(), 2);
        assert_eq!(state.boot_regions()[0].kind, USABLE_KIND);
        assert_eq!(state.boot_regions()[1].kind, 1);
        assert_eq!(state.boot_regions()[1].base, 0x300000);
    }

    #[test]
    fn moved_state_retains_boot_record_and_allocates_disjoint_next_run() {
        let mut state = initialize();
        let first = state.reservation(0).unwrap();
        let next = state.reserve(1, 2).unwrap();
        assert_eq!(next.start, first.start + 2 * PAGE_BYTES);
        assert_eq!(state.reservation(0), Some(first));
        assert_eq!(state.reservation(1), Some(next));
    }
}
