//! Bootstrap-owned kernel state. This is not global physical-memory authority.
use crate::frame_registry::{FrameReservation, TransactionError, TransactionalFrameAllocator};
use crate::memory::{BootMapSnapshot, Region};

pub struct KernelState<const N: usize> {
    frames: TransactionalFrameAllocator<N>,
    boot_map: BootMapSnapshot,
}

// The feature probe and host fixture both require exclusive access.
// The first word is a diagnostic receipt for paused QEMU, never authority.
#[cfg(any(test, feature = "transition-stack-smoke"))]
#[repr(C, align(4096))]
pub(crate) struct StatePage {
    first_frame: u64,
    slot: StateSlot,
}

// An explicit zero tag keeps the empty slot in BSS. A nested Option can
// encode None with a nonzero value in the reservation array. Both variants
// must stay inline because the guest has no heap.
#[cfg(any(test, feature = "transition-stack-smoke"))]
#[repr(u8)]
#[allow(clippy::large_enum_variant)]
enum StateSlot {
    Empty = 0,
    Installed(KernelState<16>) = 1,
}

#[cfg(any(test, feature = "transition-stack-smoke"))]
const _: () = {
    assert!(core::mem::offset_of!(StatePage, slot) == 8);
    assert!(core::mem::size_of::<StatePage>() == crate::memory::PAGE_BYTES as usize);
    assert!(core::mem::align_of::<StatePage>() == crate::memory::PAGE_BYTES as usize);
};

#[cfg(any(test, feature = "transition-stack-smoke"))]
impl StatePage {
    pub(crate) const fn new() -> Self {
        Self {
            first_frame: 0,
            slot: StateSlot::Empty,
        }
    }

    fn insert(&mut self, state: KernelState<16>) -> Option<KernelState<16>> {
        if matches!(self.slot, StateSlot::Empty) {
            self.slot = StateSlot::Installed(state);
            None
        } else {
            Some(state)
        }
    }

    #[cfg(any(test, feature = "stack-handoff-smoke"))]
    pub(crate) fn matches_boot(&self, first: u64, count: usize) -> bool {
        let StateSlot::Installed(state) = &self.slot else {
            return false;
        };
        self.first_frame == first
            && count != 0
            && state.boot_regions().len() == count
            && state
                .reservation(0)
                .is_some_and(|r| r.start == first && r.pages == 2 && r.owner == 1)
    }

    // Any failure after insertion is terminal. Never reset or reissue the pool.
    pub(crate) fn install(&mut self, state: KernelState<16>) -> bool {
        let Some(boot) = state.reservation(0) else {
            return false;
        };
        let regions = state.boot_regions();
        let summary = (
            regions.len(),
            regions.first().copied(),
            regions.last().copied(),
        );
        if regions.is_empty() || boot.start == 0 || self.insert(state).is_some() {
            return false;
        }
        let StateSlot::Installed(saved) = core::hint::black_box(&self.slot) else {
            return false;
        };
        let map = saved.boot_regions();
        let observed = (map.len(), map.first().copied(), map.last().copied());
        if saved.reservation(0) != Some(boot) || observed != summary {
            return false;
        }
        self.first_frame = boot.start;
        core::hint::black_box(&*self);
        true
    }
}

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
        use core::mem::{offset_of, size_of};

        assert_eq!(offset_of!(HostProbe, page), 4 * 4096);
        assert_eq!(size_of::<HostProbe>(), 5 * 4096);
        let mut probe = Box::new(HostProbe {
            stack: [0xa5; 4 * 4096],
            page: StatePage::new(),
        });
        assert!(matches!(probe.page.slot, StateSlot::Empty));

        assert!(!probe.page.matches_boot(MIN_PHYSICAL_ADDRESS, 2));

        // Lend the producer exclusive access. It exits before the consumer
        // borrows the slot. No lock or shared mutable static is involved.
        std::thread::scope(|scope| {
            let page = &mut probe.page;
            scope.spawn(move || {
                let mut state = fixture::<16>(MIN_PHYSICAL_ADDRESS);
                state.reserve(1, 7).unwrap();
                assert!(page.install(state));
            });
        });

        assert_eq!(probe.page.first_frame, MIN_PHYSICAL_ADDRESS);
        assert!(probe.page.matches_boot(MIN_PHYSICAL_ADDRESS, 2));
        assert!(!probe.page.matches_boot(MIN_PHYSICAL_ADDRESS, 1));
        assert!(!probe
            .page
            .matches_boot(MIN_PHYSICAL_ADDRESS + PAGE_BYTES, 2));
        let other = MIN_PHYSICAL_ADDRESS + 8 * PAGE_BYTES;
        assert!(!probe.page.install(fixture::<16>(other)));
        assert_eq!(probe.page.first_frame, MIN_PHYSICAL_ADDRESS);
        let Some(rejected) = probe.page.insert(fixture::<16>(other)) else {
            panic!("second initialization replaced the first state");
        };
        assert_eq!(rejected.reservation(0).unwrap().start, other);
        assert_eq!(rejected.reservation(1), None);

        let StateSlot::Installed(state) = &mut probe.page.slot else {
            panic!("first state was lost");
        };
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
