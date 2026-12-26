//! Only stack-handoff-smoke activates this stack under inherited mappings.
//! The feature-only QEMU probe touches kernel BSS under Limine's mappings.

pub const PAGE_BYTES: usize = 4096;
pub const STACK_PAGES: usize = 4;
pub const STACK_BYTES: usize = PAGE_BYTES * STACK_PAGES;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StackProbeError {
    NullAddress,
    WrongLength,
    Unaligned,
    AddressOverflow,
    NonCanonical,
    ReadbackMismatch,
}

const fn is_canonical_48(address: u64) -> bool {
    let upper = address >> 48;
    let sign = (address >> 47) & 1;
    if sign == 0 {
        upper == 0
    } else {
        upper == 0xffff
    }
}

/// Lower edge of the minimum Limine x86-64 stack window. The entry RSP
/// points at an eight-byte dummy return slot. No pointer is dereferenced.
/// A larger allocation could extend lower. This probe requires the sampled
/// RSP and its preceding word to remain inside the minimum window.
pub fn minimum_stack_base(entry_rsp: u64, sampled_rsp: u64) -> Option<u64> {
    let top = entry_rsp.checked_add(8)?;
    let base = top.checked_sub(64 * 1024)?;
    if !top.is_multiple_of(16)
        || base == 0
        || !is_canonical_48(base)
        || !is_canonical_48(top - 1)
        || !sampled_rsp.is_multiple_of(8)
        || sampled_rsp > entry_rsp
        || sampled_rsp.checked_sub(8)? < base
    {
        return None;
    }
    Some(base)
}

/// Numeric range validation only, NOT mapping or ownership evidence.
pub fn validate_storage_range(base: u64, bytes: usize) -> Result<(), StackProbeError> {
    if base == 0 {
        return Err(StackProbeError::NullAddress);
    }
    if bytes != STACK_BYTES {
        return Err(StackProbeError::WrongLength);
    }
    if base & ((PAGE_BYTES as u64) - 1) != 0 {
        return Err(StackProbeError::Unaligned);
    }
    let last = base
        .checked_add((bytes - 1) as u64)
        .ok_or(StackProbeError::AddressOverflow)?;
    if !is_canonical_48(base) || !is_canonical_48(last) {
        return Err(StackProbeError::NonCanonical);
    }
    Ok(())
}

#[cfg(feature = "transition-stack-smoke")]
#[repr(C, align(4096))]
struct ProbeStorage {
    stack: [u8; STACK_BYTES],
    state_slot: crate::kernel_state::StatePage,
}

// Reserve a distinct page above the downward-growing stack. The base
// probe installs state without activating the adjacent stack.
#[cfg(feature = "transition-stack-smoke")]
const _: () = {
    use crate::kernel_state::KernelState;
    use core::mem::{align_of, offset_of, size_of};

    assert!(size_of::<KernelState<16>>() <= PAGE_BYTES);
    assert!(align_of::<KernelState<16>>() <= PAGE_BYTES);
    assert!(offset_of!(ProbeStorage, state_slot) == STACK_BYTES);
    assert!(size_of::<ProbeStorage>() == STACK_BYTES + PAGE_BYTES);
};

// The host checks the symbol in the packaged ELF against the logged stack
// address. This image reservation grants no frame allocation authority.
#[cfg(feature = "transition-stack-smoke")]
#[used]
// SAFETY: This feature owns this unique symbol in the freestanding image.
#[unsafe(no_mangle)]
static mut EMBERS_M06_PROBE_STORAGE: ProbeStorage = ProbeStorage {
    stack: [0; STACK_BYTES],
    state_slot: crate::kernel_state::StatePage::new(),
};

/// # Safety
/// The single BSP must have exclusive access to the mapped probe page.
/// No interrupt handler or other CPU may access it during installation.
#[cfg(feature = "transition-stack-smoke")]
pub unsafe fn install_state(state: crate::kernel_state::KernelState<16>) -> bool {
    // SAFETY: Only the fifth page is borrowed, with exclusivity from the
    // caller. The stack probe has finished and holds no live references.
    let page = unsafe { core::ptr::addr_of_mut!(EMBERS_M06_PROBE_STORAGE.state_slot) };
    // SAFETY: The page is statically initialized, aligned and exclusively held.
    unsafe { (*page).install(state) }
}

/// Probe the first and last byte of each 4 KiB page, restoring original bytes.
///
/// # Safety
/// Call once on the single BSP with interrupts disabled and Limine's writable
/// BSS mappings active. No other code may access this private static. An
/// invalid inherited mapping can produce a fatal page fault in this opt-in
/// QEMU test. Never call it from the normal boot configuration.
#[cfg(feature = "transition-stack-smoke")]
pub unsafe fn probe_inherited_mappings() -> Result<u64, StackProbeError> {
    use core::ptr::{addr_of_mut, read_volatile, write_volatile};
    // SAFETY: This feature-only probe runs exclusively on the BSP, and only
    // forms a raw pointer to private BSS storage. It creates no Rust reference.
    let storage = unsafe { addr_of_mut!(EMBERS_M06_PROBE_STORAGE.stack).cast::<u8>() };
    validate_storage_range(storage as u64, STACK_BYTES)?;

    for page in 0..STACK_PAGES {
        for within_page in [0, PAGE_BYTES - 1] {
            let offset = page * PAGE_BYTES + within_page;
            // SAFETY: The addresses remain within the private static; this
            // BSP-only QEMU probe assumes Limine's writable BSS mappings.
            unsafe {
                let location = storage.add(offset);
                let original = read_volatile(location);
                let changed = original ^ (0xa5 ^ page as u8);
                write_volatile(location, changed);
                let observed = read_volatile(location);
                write_volatile(location, original);
                if observed != changed {
                    return Err(StackProbeError::ReadbackMismatch);
                }
            }
        }
    }
    Ok(storage as u64)
}

// Check virtual separation before the one-way move. This cannot prove
// physical disjointness. The opt-in test trusts Limine until QEMU inspection.
#[cfg(any(test, feature = "stack-handoff-smoke"))]
pub fn handoff_top(base: u64, slot: u64, old_base: u64) -> Option<u64> {
    validate_storage_range(base, STACK_BYTES).ok()?;
    let top = base.checked_add(STACK_BYTES as u64)?;
    let end = top.checked_add(PAGE_BYTES as u64)?;
    let old_end = old_base.checked_add(65536)?;
    if slot != top || !is_canonical_48(end - 1) || (base < old_end && old_base < end) {
        return None;
    }
    Some(top)
}

#[cfg(feature = "stack-handoff-smoke")]
pub fn slot_address() -> u64 {
    // SAFETY: Only form a raw pointer to the statically allocated field.
    unsafe { core::ptr::addr_of!(EMBERS_M06_PROBE_STORAGE.state_slot) as u64 }
}

/// # Safety
/// Only the BSP may call this after installation. The page must remain
/// mapped and there must be no concurrent access or subsequent mutation.
#[cfg(feature = "stack-handoff-smoke")]
pub unsafe fn retained(first: u64, count: usize) -> bool {
    // SAFETY: The caller excludes mutation. Borrow only the state page,
    // never the adjacent bytes now in use by the CPU stack.
    let page = unsafe { core::ptr::addr_of!(EMBERS_M06_PROBE_STORAGE.state_slot) };
    // SAFETY: This pointer addresses the initialized, aligned field above.
    unsafe { (&*core::hint::black_box(page)).matches_boot(first, count) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bootstrap_window_includes_return_slot_and_bounds_the_sample() {
        let base = 0xffff_8000_0010_0010;
        let entry = base + 65536 - 8;
        assert_eq!(minimum_stack_base(entry, entry), Some(base));
        assert_eq!(minimum_stack_base(entry, base + 8), Some(base));
        for bad in [base, base - 8, entry + 8, entry - 1] {
            assert_eq!(minimum_stack_base(entry, bad), None);
        }
        // 0xfff8 gives a null base; 0xffff_8000_0000_7ff8 starts in the canonical hole.
        for bad in [
            0x1008,
            0xfff8,
            entry - 8,
            0x0000_8000_0000_0008,
            0xffff_8000_0000_7ff8,
            u64::MAX,
        ] {
            assert_eq!(minimum_stack_base(bad, bad), None);
        }
    }

    #[test]
    fn handoff_requires_a_distinct_stack_and_exact_state_boundary() {
        let base = 0x200000;
        let top = base + STACK_BYTES as u64;
        assert_eq!(handoff_top(base, top, base - 65536), Some(top));
        assert_eq!(handoff_top(base, top, top + 4096), Some(top));
        assert_eq!(handoff_top(base, top, base - 65536 + 16), None);
        assert_eq!(handoff_top(base, top, top), None);
        assert_eq!(handoff_top(base, top + 8, 0x100000), None);
        assert_eq!(handoff_top(base + 8, top + 8, 0x100000), None);
        assert_eq!(handoff_top(base, top, u64::MAX), None);
    }

    #[test]
    fn accepts_aligned_canonical_ranges_in_either_half() {
        for start in [0x0040_0000, 0xffff_ffff_8000_0000] {
            assert_eq!(validate_storage_range(start, STACK_BYTES), Ok(()));
        }
    }

    #[test]
    fn rejects_null_unaligned_and_wrong_length() {
        assert_eq!(
            validate_storage_range(0, STACK_BYTES),
            Err(StackProbeError::NullAddress)
        );
        assert_eq!(
            validate_storage_range(0x1001, STACK_BYTES),
            Err(StackProbeError::Unaligned)
        );
        assert_eq!(
            validate_storage_range(0x1000, STACK_BYTES - 1),
            Err(StackProbeError::WrongLength)
        );
    }

    #[test]
    fn rejects_noncanonical_start_or_end() {
        assert_eq!(
            validate_storage_range(0x0000_8000_0000_0000, STACK_BYTES),
            Err(StackProbeError::NonCanonical)
        );
        assert_eq!(
            validate_storage_range(0x0000_7fff_ffff_f000, STACK_BYTES),
            Err(StackProbeError::NonCanonical)
        );
    }

    #[test]
    fn rejects_address_overflow() {
        assert_eq!(
            validate_storage_range(0xffff_ffff_ffff_f000, STACK_BYTES),
            Err(StackProbeError::AddressOverflow)
        );
    }
}
