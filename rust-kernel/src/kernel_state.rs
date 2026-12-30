//! Bootstrap-owned kernel state. This is not global physical-memory authority.
use crate::frame_registry::{FrameReservation, TransactionError, TransactionalFrameAllocator};
use crate::memory::{BootMapSnapshot, Region};
use core::cell::UnsafeCell;
use core::mem::MaybeUninit;
use core::sync::atomic::{AtomicBool, Ordering};

pub struct KernelState<const N: usize> {
    frames: TransactionalFrameAllocator<N>,
    boot_map: BootMapSnapshot,
}

pub struct StateSlot<const N: usize> {
    installed: AtomicBool,
    value: UnsafeCell<MaybeUninit<KernelState<N>>>,
}

// SAFETY: `installed` synchronizes writes to `value` via `AcqRel`/`Acquire`
// `compare_exchange`, so at most one caller ever accesses `value` and obtains
// the unique `&'static mut KernelState<N>`. `KernelState<N>` is `Send`, and
// `StateSlot` provides no other reader and no `Drop` touching `value`.
unsafe impl<const N: usize> Sync for StateSlot<N> {}

impl<const N: usize> StateSlot<N> {
    pub const fn empty() -> Self {
        Self {
            installed: AtomicBool::new(false),
            value: UnsafeCell::new(MaybeUninit::uninit()),
        }
    }

    #[allow(clippy::mut_from_ref)]
    pub fn install(&'static self, state: KernelState<N>) -> Option<&'static mut KernelState<N>> {
        self.installed
            .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .ok()?;
        // SAFETY: Winning `compare_exchange(false, true, ...)` guarantees
        // exclusive access to `self.value` for `self`'s `'static` lifetime
        // because `installed` and `value` are private and never reset.
        Some(unsafe { (*self.value.get()).write(state) })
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

    fn initialize() -> KernelState<2> {
        let usable = Region {
            base: MIN_PHYSICAL_ADDRESS,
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

    #[test]
    fn state_slot_installs_once_and_rejects_second_install() {
        let slot: &'static StateSlot<2> = Box::leak(Box::new(StateSlot::empty()));
        let first = slot.install(initialize()).expect("first install succeeds");
        let extra = first.reserve(1, 2).unwrap();
        assert!(slot.install(initialize()).is_none());
        assert_eq!(first.reservation(1), Some(extra));
    }
}
