//! Fixed-capacity, no_std frame accounting; does not dereference physical memory.
pub const PAGE_BYTES: u64 = 4096;
pub const MIN_PHYSICAL_ADDRESS: u64 = 0x0010_0000;
pub const USABLE_KIND: u64 = 0;
pub const BOOTLOADER_RECLAIMABLE_KIND: u64 = 5;
pub const MAX_BOOT_REGIONS: usize = 128;
pub const REQUIRED_BOOT_PAGES: u64 = 16;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Region {
    pub base: u64,
    pub length: u64,
    pub kind: u64,
}

impl Region {
    pub const EMPTY: Self = Self {
        base: 0,
        length: 0,
        kind: 0,
    };
}

/// Immutable copy of Limine's boot-time region descriptions.
///
/// This is copied metadata, NOT proof of physical ownership, valid CPU
/// mappings, DMA isolation, or reclamation safety. The bootloader handoff
/// remains trusted; callers must not treat region kinds as capabilities.
/// Entries other than kinds 0 and 5 may overlap; this is not a disjoint
/// partition. Construction checks the count, not whether selection validated it.
pub struct BootMapSnapshot {
    regions: &'static [Region],
}

impl BootMapSnapshot {
    pub fn from_retained(regions: &'static [Region]) -> Option<Self> {
        if regions.is_empty() || regions.len() > MAX_BOOT_REGIONS {
            return None;
        }
        Some(Self { regions })
    }

    /// Retain only the copied entries; reject malformed lengths before slicing.
    /// This does not independently validate the region values or provenance.
    #[cfg(test)]
    pub fn from_copied_entries(regions: [Region; MAX_BOOT_REGIONS], count: usize) -> Option<Self> {
        if count == 0 || count > MAX_BOOT_REGIONS {
            return None;
        }
        let leaked: &'static [Region; MAX_BOOT_REGIONS] = Box::leak(Box::new(regions));
        Self::from_retained(&leaked[..count])
    }

    pub fn regions(&self) -> &[Region] {
        self.regions
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MapError {
    EmptyMap,
    ZeroLength,
    AddressOverflow,
    OverlappingRegions,
    InvalidMinimum,
    NoUsableSpan,
}

/// Errors for a bounded contiguous reservation from one monotonic pool.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ReservationError {
    ZeroPages,
    AddressOverflow,
    InsufficientFrames,
}

/// Immutable description of physical frame numbers, never a mapped pointer
/// or transferable authority. Dropping this value does not free the frames.
#[derive(Debug, PartialEq, Eq)]
pub struct FrameRun {
    start: u64,
    pages: u64,
}

impl FrameRun {
    /// Host/stack-smoke evidence only. Call on a preview of the entire initial
    /// pool, including frames that may already be reserved by observation time.
    /// Require one kind-5 descriptor per whole intersecting frame, including
    /// both partial edges. This does not issue authority or release any frame.
    #[cfg(any(test, feature = "transition-stack-smoke"))]
    pub fn bootstrap_pages_outside_pool(&self, regions: &[Region], base: u64) -> Option<u64> {
        if regions.is_empty() || regions.len() > MAX_BOOT_REGIONS {
            return None;
        }
        let first = base & !(PAGE_BYTES - 1);
        let end = page_align_up(base.checked_add(65536)?)?;
        let bytes = self.pages.checked_mul(PAGE_BYTES)?;
        let pool_end = self.start.checked_add(bytes)?;
        if first < pool_end && self.start < end {
            return None;
        }
        let pages = (end - first) / PAGE_BYTES;
        for page in 0..pages {
            // The checked exclusive end bounds these additions.
            let frame = first + page * PAGE_BYTES;
            let limit = frame + PAGE_BYTES;
            let mut covered = false;
            for region in regions {
                let stop = region.base.checked_add(region.length)?;
                if region.length == 0 {
                    return None;
                }
                if region.base < limit && frame < stop {
                    if covered
                        || region.kind != BOOTLOADER_RECLAIMABLE_KIND
                        || region.base > frame
                        || stop < limit
                    {
                        return None;
                    }
                    covered = true;
                }
            }
            if !covered {
                return None;
            }
        }
        Some(pages)
    }

    /// Get a physical frame number within the reserved run, not a virtual address.
    pub fn address_at(&self, index: u64) -> Option<u64> {
        if index >= self.pages {
            return None;
        }
        let offset = index.checked_mul(PAGE_BYTES)?;
        self.start.checked_add(offset)
    }
}

/// Monotonic bookkeeping for one BSP; not hardware ownership or a page table.
/// The same physical range must never be supplied to a second FramePool.
#[derive(Debug, PartialEq, Eq)]
pub struct FramePool {
    next: u64,
    end: u64,
}

impl FramePool {
    fn checked_run(next: u64, end: u64, pages: u64) -> Result<FrameRun, ReservationError> {
        if pages == 0 {
            return Err(ReservationError::ZeroPages);
        }
        let bytes = pages
            .checked_mul(PAGE_BYTES)
            .ok_or(ReservationError::AddressOverflow)?;
        // A representable request that exceeds the pool is exhaustion even
        // near u64::MAX. An admitted extent cannot overflow next + bytes.
        let available = end
            .checked_sub(next)
            .ok_or(ReservationError::AddressOverflow)?;
        if bytes > available {
            return Err(ReservationError::InsufficientFrames);
        }
        Ok(FrameRun { start: next, pages })
    }

    /// Validate a nonempty consecutive reservation without advancing the pool.
    /// Error precedence: zero pages, byte-count overflow, invalid pool bounds,
    /// then insufficient frames. Capacity is checked before address addition.
    pub fn preview_contiguous(&self, pages: u64) -> Result<FrameRun, ReservationError> {
        Self::checked_run(self.next, self.end, pages)
    }

    /// Atomically reserve a nonempty, consecutive run of frame numbers.
    /// Validation errors and exhaustion leave the pool unchanged.
    pub fn reserve_contiguous(&mut self, pages: u64) -> Result<FrameRun, ReservationError> {
        let run = Self::checked_run(self.next, self.end, pages)?;
        let bytes = pages
            .checked_mul(PAGE_BYTES)
            .ok_or(ReservationError::AddressOverflow)?;
        self.next = self
            .next
            .checked_add(bytes)
            .ok_or(ReservationError::AddressOverflow)?;
        Ok(run)
    }

    // Host-only raw single-frame fixture. Live allocations use the registry.
    #[cfg(test)]
    pub fn claim(&mut self) -> Option<u64> {
        self.reserve_contiguous(1).ok()?.address_at(0)
    }

    pub const fn remaining(&self) -> u64 {
        (self.end - self.next) / PAGE_BYTES
    }
}

fn page_align_up(address: u64) -> Option<u64> {
    address
        .checked_add(PAGE_BYTES - 1)
        .map(|value| value & !(PAGE_BYTES - 1))
}

// One production permit for this kernel image. Consuming it is irreversible,
// including when memory-map validation later fails.
static BOOT_POOL_ISSUED: core::sync::atomic::AtomicBool =
    core::sync::atomic::AtomicBool::new(false);

#[derive(Debug, PartialEq, Eq)]
pub struct BootPoolPermit {
    _private: (),
}

pub fn claim_boot_pool_permit() -> Option<BootPoolPermit> {
    use core::sync::atomic::Ordering;
    BOOT_POOL_ISSUED
        .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
        .ok()
        .map(|_| BootPoolPermit { _private: () })
}

/// The permit is consumed even when validation fails. This only controls pool
/// construction through this module; it does not establish hardware ownership.
pub fn select_boot_pool(
    _permit: BootPoolPermit,
    regions: &[Region],
    min_pages: u64,
) -> Result<FramePool, MapError> {
    select_pool(regions, min_pages)
}

// Pure selector exposed to host tests only; it does not represent authority.
#[cfg(test)]
pub fn choose_pool(regions: &[Region], min_pages: u64) -> Result<FramePool, MapError> {
    select_pool(regions, min_pages)
}

/// Check every boot-map entry before issuing a frame. The Limine protocol
/// guarantees that usable and bootloader-reclaimable regions are disjoint
/// from every other entry. Other non-usable entries may overlap each other;
/// only usable entries are eligible for frame selection.
fn select_pool(regions: &[Region], min_pages: u64) -> Result<FramePool, MapError> {
    if regions.is_empty() {
        return Err(MapError::EmptyMap);
    }
    if min_pages == 0 {
        return Err(MapError::InvalidMinimum);
    }

    let mut choice: Option<FramePool> = None;
    for (index, region) in regions.iter().enumerate() {
        if region.length == 0 {
            return Err(MapError::ZeroLength);
        }
        let end = region
            .base
            .checked_add(region.length)
            .ok_or(MapError::AddressOverflow)?;
        for earlier in &regions[..index] {
            let earlier_end = earlier
                .base
                .checked_add(earlier.length)
                .ok_or(MapError::AddressOverflow)?;
            // Both USABLE (0) and BOOTLOADER_RECLAIMABLE (5) must be
            // disjoint from every entry, per Limine's memory-map contract.
            if region.base < earlier_end
                && earlier.base < end
                && (region.kind == USABLE_KIND
                    || earlier.kind == USABLE_KIND
                    || region.kind == BOOTLOADER_RECLAIMABLE_KIND
                    || earlier.kind == BOOTLOADER_RECLAIMABLE_KIND)
            {
                return Err(MapError::OverlappingRegions);
            }
        }

        if region.kind != USABLE_KIND {
            continue;
        }
        let first = region.base.max(MIN_PHYSICAL_ADDRESS);
        let start = page_align_up(first).ok_or(MapError::AddressOverflow)?;
        let aligned_end = end & !(PAGE_BYTES - 1);
        if start >= aligned_end || (aligned_end - start) / PAGE_BYTES < min_pages {
            continue;
        }
        if choice.as_ref().is_none_or(|best| start < best.next) {
            choice = Some(FramePool {
                next: start,
                end: aligned_end,
            });
        }
    }
    choice.ok_or(MapError::NoUsableSpan)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn region(base: u64, length: u64, kind: u64) -> Region {
        Region { base, length, kind }
    }

    #[test]
    fn bootstrap_requires_complete_unique_reclaimable_frames() {
        let base = 0x400000;
        let page = PAGE_BYTES;
        let usable = region(base - 16 * page, 16 * page, 0);
        let stack = region(base, 17 * page, 5);
        let mut pool = choose_pool(&[stack, usable], 16).unwrap();
        let span = pool.preview_contiguous(pool.remaining()).unwrap();
        let check = |map: &[Region], start| span.bootstrap_pages_outside_pool(map, start);
        assert_eq!(check(&[usable, stack], base), Some(16));
        assert_eq!(check(&[stack, usable], base + 16), Some(17));
        assert_eq!(pool.claim(), Some(usable.base));
        // Even a fabricated map cannot hide overlap with the already claimed frame.
        let conflict = region(usable.base - 15 * page, 16 * page, 5);
        assert_eq!(check(&[conflict], conflict.base), None);
        assert_eq!(check(&[stack, stack], base), None);
        assert_eq!(check(&[stack, region(base + 1, 1, 0)], base), None);
        assert_eq!(check(&[region(base, 16 * page, 5)], base + 16), None);
        assert_eq!(check(&[region(base + 16, 17 * page, 5)], base + 16), None);
        // The descriptor stops inside the last page, which stays partly unclassified.
        assert_eq!(check(&[region(base, 17 * page - 1, 5)], base + 16), None);
        // Overlap with the pool's last frame counts, but touching its first does not.
        let tail = region(base - page, 17 * page, 5);
        assert_eq!(check(&[tail], tail.base), None);
        let below = region(usable.base - 16 * page, 16 * page, 5);
        assert_eq!(check(&[below], below.base), Some(16));
        assert_eq!(check(&[stack, region(base + 40 * page, 0, 5)], base), None);
        // One entry over the supported maximum is rejected, not ignored.
        let mut full = [region(0, 1, 1); MAX_BOOT_REGIONS + 1];
        full[0] = stack;
        assert_eq!(check(&full[..MAX_BOOT_REGIONS], base), Some(16));
        assert_eq!(check(&full, base), None);
        assert_eq!(check(&[stack], u64::MAX - 65535), None);
        assert_eq!(check(&[stack, region(u64::MAX, 1, 5)], base), None);
        for slot in 0..17 {
            let mut map = [Region::EMPTY; 17];
            for (i, item) in map.iter_mut().enumerate() {
                *item = region(base + i as u64 * page, page, 5);
            }
            assert_eq!(check(&map, base + 16), Some(17));
            for kind in [0, 1, 6, u64::MAX] {
                map[slot].kind = kind;
                assert_eq!(check(&map, base + 16), None);
            }
            map.swap(slot, 16);
            assert_eq!(check(&map[..16], base + 16), None);
        }
    }

    #[test]
    fn copied_boot_map_snapshot_keeps_entries_without_limine_pointers() {
        let usable = region(0x100000, 4 * PAGE_BYTES, USABLE_KIND);
        let reserved = region(0x300000, PAGE_BYTES, 1);
        let mut copied = [Region::EMPTY; MAX_BOOT_REGIONS];
        copied[0] = usable;
        copied[1] = reserved;
        let snapshot = BootMapSnapshot::from_copied_entries(copied, 2).unwrap();

        // The snapshot owns its bytes, independent of the caller's array.
        copied[1] = region(0x400000, PAGE_BYTES, 2);
        assert_eq!(snapshot.regions(), &[usable, reserved]);
        assert_eq!(snapshot.regions().get(2), None);
        assert!(BootMapSnapshot::from_copied_entries(copied, 0).is_none());
        assert!(BootMapSnapshot::from_copied_entries(copied, MAX_BOOT_REGIONS + 1).is_none());
        assert!(BootMapSnapshot::from_retained(&[]).is_none());
        let oversized: &'static [Region] =
            Box::leak(Box::new([Region::EMPTY; MAX_BOOT_REGIONS + 1]));
        assert!(BootMapSnapshot::from_retained(oversized).is_none());
        assert_eq!(
            BootMapSnapshot::from_copied_entries(copied, MAX_BOOT_REGIONS)
                .map(|s| s.regions().len()),
            Some(MAX_BOOT_REGIONS)
        );
    }

    // This test alone consumes the production static in each host test binary.
    // Release all callers together, then join every worker before validation.
    fn contended_claims() -> Vec<BootPoolPermit> {
        use std::sync::{Arc, Barrier};
        use std::thread;

        const CALLERS: usize = 8;
        let start = Arc::new(Barrier::new(CALLERS));
        let workers: Vec<_> = (0..CALLERS)
            .map(|_| {
                let start = Arc::clone(&start);
                thread::spawn(move || {
                    start.wait();
                    claim_boot_pool_permit()
                })
            })
            .collect();
        workers
            .into_iter()
            .filter_map(|worker| worker.join().unwrap())
            .collect()
    }

    #[test]
    fn concurrent_claims_have_one_winner_and_failure_consumes_permit() {
        let mut permits = contended_claims();
        assert_eq!(permits.len(), 1);
        let permit = permits.pop().unwrap();
        assert_eq!(claim_boot_pool_permit(), None);

        // Only the permit is contested. Map parsing stays single-threaded.
        assert_eq!(select_boot_pool(permit, &[], 1), Err(MapError::EmptyMap));
        assert!(contended_claims().is_empty());
        assert_eq!(claim_boot_pool_permit(), None);
    }

    #[test]
    fn empty_map_and_zero_minimum_fail() {
        assert_eq!(choose_pool(&[], 1), Err(MapError::EmptyMap));
        assert_eq!(
            choose_pool(&[region(0x100000, PAGE_BYTES, 0)], 0),
            Err(MapError::InvalidMinimum)
        );
    }

    #[test]
    fn deterministic_selection_independent_of_entry_order() {
        let low = region(0x100000, 64 * PAGE_BYTES, 0);
        let high = region(0x400000, 32 * PAGE_BYTES, 0);
        let reserved = region(0x300000, PAGE_BYTES, 2);
        for map in [[high, reserved, low], [low, high, reserved]] {
            assert_eq!(choose_pool(&map, 16).unwrap().claim(), Some(0x100000));
        }
    }

    #[test]
    fn reserved_or_low_memory_is_never_claimed() {
        let map = [
            region(0, 0xa0000, 0),
            region(0x100000, 64 * PAGE_BYTES, 1),
            region(0x200000, 32 * PAGE_BYTES, 0),
        ];
        assert_eq!(choose_pool(&map, 16).unwrap().claim(), Some(0x200000));
    }

    #[test]
    fn alignment_rounds_inward() {
        let map = [region(0x100003, 17 * PAGE_BYTES + 10, 0)];
        let mut pool = choose_pool(&map, 16).unwrap();
        assert_eq!(pool.claim(), Some(0x101000));
        assert_eq!(pool.remaining(), 15);
    }

    #[test]
    fn zero_length_and_address_overflow_fail() {
        assert_eq!(
            choose_pool(&[region(0x100000, 0, 0)], 1),
            Err(MapError::ZeroLength)
        );
        assert_eq!(
            choose_pool(&[region(u64::MAX - 5, 10, 2)], 1),
            Err(MapError::AddressOverflow)
        );
    }

    #[test]
    fn usable_overlap_is_rejected_in_any_entry_order() {
        let usable = region(0x100000, 64 * PAGE_BYTES, USABLE_KIND);
        let reserved = region(0x102000, PAGE_BYTES, 1);
        let other_usable = region(0x103000, 2 * PAGE_BYTES, USABLE_KIND);
        for map in [
            [usable, reserved],
            [reserved, usable],
            [usable, other_usable],
        ] {
            assert_eq!(choose_pool(&map, 16), Err(MapError::OverlappingRegions));
        }
    }

    #[test]
    fn bootloader_reclaimable_overlap_is_rejected_in_any_entry_order() {
        let reclaimable = region(0x100000, 8 * PAGE_BYTES, BOOTLOADER_RECLAIMABLE_KIND);
        let reserved = region(0x104000, 8 * PAGE_BYTES, 1);
        let other_reclaimable = region(0x102000, 8 * PAGE_BYTES, BOOTLOADER_RECLAIMABLE_KIND);
        let usable = region(0x200000, 32 * PAGE_BYTES, USABLE_KIND);

        for map in [
            [reclaimable, reserved, usable],
            [reserved, reclaimable, usable],
            [reclaimable, other_reclaimable, usable],
            [usable, reserved, reclaimable],
        ] {
            assert_eq!(choose_pool(&map, 16), Err(MapError::OverlappingRegions));
        }
    }

    #[test]
    fn overlapping_nonusable_regions_do_not_poison_valid_usable_memory() {
        // A conforming Limine map may overlap non-usable region types.
        let reserved = region(0x100000, 8 * PAGE_BYTES, 1);
        let acpi = region(0x104000, 8 * PAGE_BYTES, 2);
        let usable = region(0x200000, 32 * PAGE_BYTES, USABLE_KIND);

        for map in [[reserved, acpi, usable], [usable, acpi, reserved]] {
            let mut pool = choose_pool(&map, 16).unwrap();
            assert_eq!(pool.claim(), Some(0x200000));
        }
    }

    #[test]
    fn limine_kind_numbers_are_pinned_to_the_protocol() {
        // Literal kinds, not the module constants: a wrong constant must fail.
        // Limine lets executable/modules (6) overlap; reclaimable (5) never may.
        let reserved = region(0x100000, 8 * PAGE_BYTES, 1);
        let usable = region(0x200000, 32 * PAGE_BYTES, 0);
        let modules = region(0x104000, 8 * PAGE_BYTES, 6);
        let reclaimable = region(0x104000, 8 * PAGE_BYTES, 5);
        assert_eq!(
            choose_pool(&[reserved, modules, usable], 16)
                .unwrap()
                .claim(),
            Some(0x200000)
        );
        assert_eq!(
            choose_pool(&[reserved, reclaimable, usable], 16),
            Err(MapError::OverlappingRegions)
        );
    }

    #[test]
    fn touching_entries_are_not_overlaps_in_any_entry_order() {
        let reclaimable = region(0x100000, 4 * PAGE_BYTES, 5);
        let reserved_low = region(0x104000, PAGE_BYTES, 1);
        let usable = region(0x200000, 32 * PAGE_BYTES, 0);
        let reserved_high = region(0x220000, PAGE_BYTES, 1);
        for map in [
            [reclaimable, reserved_low, usable, reserved_high],
            [reserved_low, reclaimable, reserved_high, usable],
        ] {
            assert_eq!(choose_pool(&map, 16).unwrap().claim(), Some(0x200000));
        }
    }

    #[test]
    fn adjacent_regions_are_not_overlapping() {
        let map = [
            region(0x100000, 16 * PAGE_BYTES, 0),
            region(0x110000, PAGE_BYTES, 1),
        ];
        assert!(choose_pool(&map, 16).is_ok());
    }

    #[test]
    fn too_short_or_entirely_reserved_fails() {
        assert_eq!(
            choose_pool(&[region(0x100000, 15 * PAGE_BYTES, 0)], 16),
            Err(MapError::NoUsableSpan)
        );
        assert_eq!(
            choose_pool(&[region(0x100000, 100 * PAGE_BYTES, 2)], 16),
            Err(MapError::NoUsableSpan)
        );
    }

    #[test]
    fn claimed_frames_are_unique_and_exhaustion_does_not_change_state() {
        let mut pool = choose_pool(&[region(0x100000, 16 * PAGE_BYTES, 0)], 16).unwrap();
        for index in 0..16 {
            assert_eq!(pool.claim(), Some(0x100000 + index * PAGE_BYTES));
        }
        assert_eq!(pool.remaining(), 0);
        assert_eq!(pool.claim(), None);
        assert_eq!(pool.claim(), None);
    }

    #[test]
    fn contiguous_reservation_preserves_addresses_and_disjoint_claims() {
        let mut pool = choose_pool(&[region(0x100000, 8 * PAGE_BYTES, 0)], 1).unwrap();
        assert_eq!(pool.claim(), Some(0x100000));

        let run = pool.reserve_contiguous(3).unwrap();
        assert_eq!(run.address_at(0), Some(0x101000));
        assert_eq!(run.address_at(1), Some(0x102000));
        assert_eq!(run.address_at(2), Some(0x103000));
        assert_eq!(run.address_at(3), None);
        assert_eq!(pool.claim(), Some(0x104000));
        assert_eq!(pool.remaining(), 3);
    }

    #[test]
    fn zero_length_reservation_does_not_consume_frames() {
        let mut pool = choose_pool(&[region(0x100000, 4 * PAGE_BYTES, 0)], 1).unwrap();
        assert_eq!(pool.reserve_contiguous(0), Err(ReservationError::ZeroPages));
        assert_eq!(pool.remaining(), 4);
        assert_eq!(pool.claim(), Some(0x100000));
    }

    #[test]
    fn insufficient_run_does_not_partially_reserve() {
        let mut pool = choose_pool(&[region(0x100000, 2 * PAGE_BYTES, 0)], 1).unwrap();
        assert_eq!(
            pool.reserve_contiguous(3),
            Err(ReservationError::InsufficientFrames)
        );
        assert_eq!(pool.remaining(), 2);
        let full_run = pool.reserve_contiguous(2).unwrap();
        assert_eq!(full_run.address_at(1), Some(0x101000));
        assert_eq!(pool.remaining(), 0);
        assert_eq!(
            pool.reserve_contiguous(1),
            Err(ReservationError::InsufficientFrames)
        );
        assert_eq!(pool.claim(), None);
    }

    #[test]
    fn oversized_reservation_arithmetic_cannot_wrap_or_advance() {
        let mut pool = choose_pool(&[region(0x100000, 4 * PAGE_BYTES, 0)], 1).unwrap();
        assert_eq!(
            pool.reserve_contiguous(u64::MAX),
            Err(ReservationError::AddressOverflow)
        );
        assert_eq!(pool.remaining(), 4);
        assert_eq!(pool.claim(), Some(0x100000));
    }

    #[test]
    fn dropping_reservation_does_not_reissue_the_run() {
        let mut pool = choose_pool(&[region(0x100000, 3 * PAGE_BYTES, 0)], 1).unwrap();
        {
            let run = pool.reserve_contiguous(2).unwrap();
            assert_eq!(run.address_at(0), Some(0x100000));
        }
        assert_eq!(pool.claim(), Some(0x102000));
        assert_eq!(pool.remaining(), 0);
    }

    #[test]
    fn reservation_errors_are_independent_of_numeric_address_domain() {
        let high = (u64::MAX & !(PAGE_BYTES - 1)) - 2 * PAGE_BYTES;
        for base in [MIN_PHYSICAL_ADDRESS, high] {
            let mut pool = choose_pool(&[region(base, 2 * PAGE_BYTES, 0)], 1).unwrap();
            for (pages, expected) in [
                (0, ReservationError::ZeroPages),
                (u64::MAX / PAGE_BYTES + 1, ReservationError::AddressOverflow),
                (3, ReservationError::InsufficientFrames),
                (u64::MAX / PAGE_BYTES, ReservationError::InsufficientFrames),
            ] {
                assert_eq!(pool.preview_contiguous(pages), Err(expected));
                assert_eq!(pool.reserve_contiguous(pages), Err(expected));
                assert_eq!(pool.remaining(), 2);
                assert_eq!(pool.next, base);
            }
            let run = pool.reserve_contiguous(2).unwrap();
            assert_eq!(run.address_at(1), Some(base + PAGE_BYTES));
            assert_eq!(pool.next, base + 2 * PAGE_BYTES);
            assert_eq!(pool.remaining(), 0);
            for (pages, expected) in [
                (0, ReservationError::ZeroPages),
                (1, ReservationError::InsufficientFrames),
                (u64::MAX / PAGE_BYTES + 1, ReservationError::AddressOverflow),
            ] {
                assert_eq!(pool.reserve_contiguous(pages), Err(expected));
                assert_eq!(pool.next, pool.end);
            }
        }
    }

    #[test]
    fn near_u64_max_does_not_wrap() {
        assert_eq!(
            choose_pool(&[region(u64::MAX - 4095, 4095, 0)], 1),
            Err(MapError::NoUsableSpan)
        );
    }
}
