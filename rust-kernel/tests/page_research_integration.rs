//! Connects the host-only leaf encoder to the synthetic page-walk model.
//! The explicit decoding below is test scaffolding, not a hardware decoder.

#[path = "../research/mapping_inventory.rs"]
mod mapping_inventory;
#[path = "../research/page_entry.rs"]
mod page_entry;
#[path = "../research/page_walk.rs"]
mod page_walk;

use page_entry::{supervisor_leaf, LeafTable};
use page_walk::{indices, Entry, Hierarchy, WalkError};

const EMPTY: Entry = Entry {
    target: 0,
    present: false,
    writable: false,
    user: false,
};

fn hierarchy(va: u64, leaf: Entry) -> Hierarchy {
    let mut h = Hierarchy {
        table_addresses: [0x1000, 0x2000, 0x3000, 0x4000],
        tables: [[EMPTY; 512]; 4],
    };
    let slots = indices(va).unwrap();
    for (level, slot) in slots.iter().copied().enumerate().take(3) {
        h.tables[level][slot] = Entry {
            target: h.table_addresses[level + 1],
            present: true,
            writable: true,
            user: true,
        };
    }
    h.tables[3][slots[3]] = leaf;
    h
}

#[test]
fn encoded_supervisor_leaf_drives_translation_and_permissions() {
    let va = 0x1234_5678_9abcu64;
    let address = 0x1234_5000u64;
    for writable in [false, true] {
        let slot = indices(va).unwrap()[3];
        let mut table = LeafTable::new();
        table.insert(slot, address, 36, writable).unwrap();
        let encoded = table.entry(slot).unwrap();
        assert_eq!(encoded, supervisor_leaf(address, 36, writable).unwrap());
        // The encoder supports only present, writable, and physical-address bits.
        assert_eq!(encoded & 0xffc, 0);
        let leaf = Entry {
            target: encoded & !0xfff,
            present: encoded & 1 != 0,
            writable: encoded & 2 != 0,
            user: encoded & 4 != 0,
        };
        let h = hierarchy(va, leaf);
        assert_eq!(h.translate(va, false, false), Ok(address + 0xabc));
        assert_eq!(h.translate(va, false, true), Err(WalkError::UserDenied));
        let write = h.translate(va, true, false);
        if writable {
            assert_eq!(write, Ok(address + 0xabc));
        } else {
            assert_eq!(write, Err(WalkError::WriteDenied));
        }
    }
}

// A host-only staged batch model, not an actual page-table constructor.
// The real M06 transition is blocked: this never touches frames, CPU page
// tables, the active root, or a CR3 writer.
#[derive(Clone, Copy)]
struct ProposedLeaf {
    slot: usize,
    frame: u64,
    exclusive: bool,
}

#[derive(Debug, PartialEq, Eq)]
enum StageError {
    Injected(usize),
    ConflictingExclusiveAlias,
    UntrackedExistingAlias,
    Leaf(page_entry::TableError),
}

// This model intentionally retains earlier staged entries after an error.
// A future builder must keep partially constructed tables uninstalled and
// establish physical-frame ownership before writing real memory.
fn stage_candidate_leaves(
    table: &mut LeafTable,
    plan: &[ProposedLeaf],
    fail_before: Option<usize>,
) -> Result<(), StageError> {
    for (index, mapping) in plan.iter().enumerate() {
        if fail_before == Some(index) {
            return Err(StageError::Injected(index));
        }
        if plan[..index]
            .iter()
            .any(|prior| prior.frame == mapping.frame && (prior.exclusive || mapping.exclusive))
        {
            return Err(StageError::ConflictingExclusiveAlias);
        }
        // The proposed batch is not an exhaustive inventory of earlier mappings.
        // Admit an existing alias only when this same batch explicitly staged it
        // as shareable. A preexisting entry has no trustworthy share metadata.
        if (0..512).any(|slot| {
            table.entry(slot).is_some_and(|entry| {
                (entry & 1 != 0)
                    && (entry & !0xfff) == mapping.frame
                    && !plan[..index].iter().any(|prior| {
                        prior.slot == slot
                            && prior.frame == mapping.frame
                            && !prior.exclusive
                            && !mapping.exclusive
                    })
            })
        }) {
            return Err(StageError::UntrackedExistingAlias);
        }
        table
            .insert(mapping.slot, mapping.frame, 36, true)
            .map_err(StageError::Leaf)?;
    }
    if fail_before == Some(plan.len()) {
        return Err(StageError::Injected(plan.len()));
    }
    Ok(())
}

fn proposed_leaves() -> [ProposedLeaf; 3] {
    [
        ProposedLeaf {
            slot: 2,
            frame: 0x4000,
            exclusive: true,
        },
        ProposedLeaf {
            slot: 3,
            frame: 0x5000,
            exclusive: true,
        },
        ProposedLeaf {
            slot: 4,
            frame: 0x6000,
            exclusive: true,
        },
    ]
}

#[test]
fn every_injected_construction_boundary_leaves_only_a_staged_prefix() {
    let plan = proposed_leaves();
    for completed in 0..=plan.len() {
        let mut candidate = LeafTable::new();
        assert_eq!(
            stage_candidate_leaves(&mut candidate, &plan, Some(completed)),
            Err(StageError::Injected(completed))
        );
        for (index, mapping) in plan.iter().enumerate() {
            let expected = if index < completed {
                mapping.frame | 0b11
            } else {
                0
            };
            assert_eq!(candidate.entry(mapping.slot), Some(expected));
        }
    }
}

#[test]
fn late_leaf_validation_error_preserves_partial_candidate_for_detection() {
    let mut plan = proposed_leaves();
    plan[2].frame = 0x6001;
    let mut candidate = LeafTable::new();
    assert_eq!(
        stage_candidate_leaves(&mut candidate, &plan, None),
        Err(StageError::Leaf(page_entry::TableError::InvalidEntry(
            page_entry::EntryError::UnalignedAddress
        )))
    );
    assert_eq!(candidate.entry(plan[0].slot), Some(0x4003));
    assert_eq!(candidate.entry(plan[1].slot), Some(0x5003));
    assert_eq!(candidate.entry(plan[2].slot), Some(0));
}

#[test]
fn occupied_middle_slot_keeps_existing_mapping_and_staged_prefix() {
    let plan = proposed_leaves();
    let mut candidate = LeafTable::new();
    // Simulate an already-occupied destination before staging begins.
    assert_eq!(candidate.insert(plan[1].slot, 0xa000, 36, true), Ok(()));

    assert_eq!(
        stage_candidate_leaves(&mut candidate, &plan, None),
        Err(StageError::Leaf(page_entry::TableError::Occupied))
    );
    // The first proposal was staged, the prior entry was not overwritten,
    // and the later proposal was never admitted.
    assert_eq!(candidate.entry(plan[0].slot), Some(0x4003));
    assert_eq!(candidate.entry(plan[1].slot), Some(0xa003));
    assert_eq!(candidate.entry(plan[2].slot), Some(0));
}

#[test]
fn exclusive_alias_is_rejected_without_banning_all_intentional_aliases() {
    let mut plan = proposed_leaves();
    plan[1].frame = plan[0].frame;

    let mut candidate = LeafTable::new();
    assert_eq!(
        stage_candidate_leaves(&mut candidate, &plan, None),
        Err(StageError::ConflictingExclusiveAlias)
    );
    assert_eq!(candidate.entry(plan[0].slot), Some(0x4003));
    assert_eq!(candidate.entry(plan[1].slot), Some(0));

    // An explicitly non-exclusive host model can represent two aliases.
    // This is not an authorization or proof that such aliases are safe.
    plan[0].exclusive = false;
    plan[1].exclusive = false;
    let mut shared_candidate = LeafTable::new();
    assert_eq!(
        stage_candidate_leaves(&mut shared_candidate, &plan, None),
        Ok(())
    );
    assert_eq!(shared_candidate.entry(plan[0].slot), Some(0x4003));
    assert_eq!(shared_candidate.entry(plan[1].slot), Some(0x4003));
}

#[test]
fn unknown_preexisting_alias_is_rejected_for_exclusive_and_shared_proposals() {
    for exclusive in [true, false] {
        let mut candidate = LeafTable::new();
        candidate.insert(23, 0x4000, 36, true).unwrap();
        let mut plan = proposed_leaves();
        plan[0].exclusive = exclusive;

        assert_eq!(
            stage_candidate_leaves(&mut candidate, &plan, None),
            Err(StageError::UntrackedExistingAlias)
        );
        // The candidate did not overwrite its older mapping or stage a new one.
        assert_eq!(candidate.entry(23), Some(0x4003));
        for mapping in plan {
            assert_eq!(candidate.entry(mapping.slot), Some(0));
        }
    }
}

// Two synthetic leaf tables, not a complete address space or activation gate.
// Branch indices in these fixed test plans are always 0 or 1.
fn stage_candidate_branches(
    tables: &mut [LeafTable; 2],
    plan: &[(usize, ProposedLeaf)],
    fail_before: Option<usize>,
) -> Result<(), StageError> {
    for (index, &(branch, mapping)) in plan.iter().enumerate() {
        if fail_before == Some(index) {
            return Err(StageError::Injected(index));
        }
        if plan[..index].iter().any(|(_, prior)| {
            prior.frame == mapping.frame && (prior.exclusive || mapping.exclusive)
        }) {
            return Err(StageError::ConflictingExclusiveAlias);
        }
        // The proposed batch is not an exhaustive inventory of earlier mappings.
        // Admit an existing alias only when this same batch explicitly staged it
        // as shareable. A preexisting entry has no trustworthy share metadata.
        if tables.iter().enumerate().any(|(table_index, table)| {
            (0..512).any(|slot| {
                table.entry(slot).is_some_and(|entry| {
                    (entry & 1 != 0)
                        && (entry & !0xfff) == mapping.frame
                        && !plan[..index].iter().any(|(prior_branch, prior)| {
                            *prior_branch == table_index
                                && prior.slot == slot
                                && prior.frame == mapping.frame
                                && !prior.exclusive
                                && !mapping.exclusive
                        })
                })
            })
        }) {
            return Err(StageError::UntrackedExistingAlias);
        }
        tables[branch]
            .insert(mapping.slot, mapping.frame, 36, true)
            .map_err(StageError::Leaf)?;
    }
    if fail_before == Some(plan.len()) {
        return Err(StageError::Injected(plan.len()));
    }
    Ok(())
}

#[test]
fn cross_branch_alias_requires_explicit_sharing() {
    for (first, second) in [(true, true), (true, false), (false, true), (false, false)] {
        let mut tables = [LeafTable::new(), LeafTable::new()];
        let plan = [
            (
                0,
                ProposedLeaf {
                    slot: 2,
                    frame: 0x4000,
                    exclusive: first,
                },
            ),
            (
                1,
                ProposedLeaf {
                    slot: 2,
                    frame: 0x4000,
                    exclusive: second,
                },
            ),
        ];
        let result = stage_candidate_branches(&mut tables, &plan, None);
        assert_eq!(tables[0].entry(2), Some(0x4003));
        if first || second {
            assert_eq!(result, Err(StageError::ConflictingExclusiveAlias));
            assert_eq!(tables[1].entry(2), Some(0));
        } else {
            assert_eq!(result, Ok(()));
            assert_eq!(tables[1].entry(2), Some(0x4003));
        }
    }
}

#[test]
fn cross_branch_failure_preserves_prefix_and_existing_entries() {
    let leaves = proposed_leaves();
    let plan = [(0, leaves[0]), (1, leaves[1]), (0, leaves[2])];
    for completed in 0..=plan.len() {
        let mut tables = [LeafTable::new(), LeafTable::new()];
        tables[1].insert(23, 0xa000, 36, true).unwrap();
        assert_eq!(
            stage_candidate_branches(&mut tables, &plan, Some(completed)),
            Err(StageError::Injected(completed))
        );
        assert_eq!(tables[1].entry(23), Some(0xa003));
        for (index, (branch, leaf)) in plan.iter().enumerate() {
            assert_eq!(
                tables[*branch].entry(leaf.slot),
                Some(if index < completed { leaf.frame | 3 } else { 0 })
            );
        }
    }
}

#[test]
fn unknown_alias_in_other_branch_is_rejected() {
    for exclusive in [true, false] {
        let mut tables = [LeafTable::new(), LeafTable::new()];
        tables[1].insert(2, 0x4000, 36, true).unwrap();
        let plan = [(
            0,
            ProposedLeaf {
                slot: 2,
                frame: 0x4000,
                exclusive,
            },
        )];
        assert_eq!(
            stage_candidate_branches(&mut tables, &plan, None),
            Err(StageError::UntrackedExistingAlias)
        );
        assert_eq!(tables[0].entry(2), Some(0));
        assert_eq!(tables[1].entry(2), Some(0x4003));
    }
}

// A synthetic 16 KiB IST1 extent within one leaf table. Both roots must
// agree with the fixture independently. The walker cannot check NX, aliases,
// hardware descriptor state, frame ownership, or safe root activation.
mod stack_survival {
    use super::*;

    const BASE: u64 = 0xffff_ffff_8000_0000;
    const PAGE: u64 = 4096;
    const BYTES: u64 = 4 * PAGE;
    // Deliberately noncontiguous to catch a check that assumes a linear run.
    const FRAMES: [u64; 5] = [0x21000, 0x35000, 0x29000, 0x47000, 0x31000];

    fn stack_root(root: u64) -> Hierarchy {
        let mut h = hierarchy(BASE, EMPTY);
        let slots = indices(BASE).unwrap();
        h.table_addresses = [root, root + PAGE, root + 2 * PAGE, root + 3 * PAGE];
        for (level, slot) in slots.into_iter().take(3).enumerate() {
            h.tables[level][slot].target = h.table_addresses[level + 1];
        }
        for (slot, target) in FRAMES.into_iter().enumerate() {
            h.tables[3][slot] = Entry {
                target,
                present: true,
                writable: true,
                user: false,
            };
        }
        h
    }

    // Check the first and last live byte in each intersected page. The
    // exclusive stack top is never itself a required byte.
    fn covers_stack(h: &Hierarchy, start: u64) -> bool {
        let end = start + BYTES;
        let mut first = start;
        while first < end {
            let page = (first - BASE) / PAGE;
            let next = (BASE + (page + 1) * PAGE).min(end);
            for va in [first, next - 1] {
                let expected = FRAMES[page as usize] + va % PAGE;
                if h.translate(va, true, false) != Ok(expected)
                    || h.translate(va, false, true) != Err(WalkError::UserDenied)
                {
                    return false;
                }
            }
            first = next;
        }
        true
    }

    #[test]
    fn either_root_can_break_stack_survival_on_any_live_page() {
        for offset in [0, 16, PAGE - 16] {
            let start = BASE + offset;
            let mut roots = [stack_root(0x1000), stack_root(0x9000)];
            let valid = |pair: &[Hierarchy; 2]| pair.iter().all(|h| covers_stack(h, start));
            assert!(valid(&roots));
            for side in 0..2 {
                for slot in 0..5 {
                    let saved = roots[side].tables[3][slot];
                    let outside = offset == 0 && slot == 4;
                    for fault in [
                        EMPTY,
                        Entry {
                            target: 0x55000,
                            ..saved
                        },
                        Entry {
                            writable: false,
                            ..saved
                        },
                        Entry {
                            user: true,
                            ..saved
                        },
                    ] {
                        roots[side].tables[3][slot] = fault;
                        assert_eq!(
                            valid(&roots),
                            outside,
                            "offset={offset} side={side} slot={slot} fault={fault:?}"
                        );
                    }
                    roots[side].tables[3][slot] = saved;
                }
            }
        }
    }

    #[test]
    fn matching_wrong_backing_and_read_only_ancestors_fail() {
        let start = BASE + 16;
        let mut old = stack_root(0x1000);
        let mut candidate = stack_root(0x9000);
        let interior = BASE + 2 * PAGE;
        for (level, slot) in indices(interior).unwrap().into_iter().take(3).enumerate() {
            candidate.tables[level][slot].writable = false;
            assert!(!covers_stack(&candidate, start));
            candidate.tables[level][slot].writable = true;
        }
        assert!(covers_stack(&candidate, start));
        old.tables[3][2].target = 0x55000;
        candidate.tables[3][2].target = 0x55000;
        assert_eq!(old.translate(interior, true, false), Ok(0x55000));
        assert_eq!(candidate.translate(interior, true, false), Ok(0x55000));
        assert!(!covers_stack(&old, start));
        assert!(!covers_stack(&candidate, start));
    }

    // Reuse the small, noncontiguous fixture for a synthetic lifetime test.
    // It does not describe the size or backing of the real Limine stack.
    // In src/main.rs, check_boot_memory returns (allocator, map). Both move
    // into KernelState. On the successful path run_kernel checks boot_regions()
    // and then reservation(0). Ending the slice borrow does not retire the
    // allocator. Assume both values need the old storage until their respective
    // last uses. Source order alone cannot establish physical placement.
    #[derive(Clone, Copy)]
    enum Event {
        CpuLeftStack,
        MapUseEnded,
        AllocatorUseEnded,
        FrameReassigned(u64),
    }

    // Assume one CPU and a complete ordered trace of these three obligations.
    // No RSP sample supplies that trace. Success never authorizes reclamation.
    fn retained_through_last_use(start: u64, events: &[Event]) -> bool {
        let Some(end) = start.checked_add(BYTES) else {
            return false;
        };
        if !(BASE..BASE + PAGE).contains(&start) {
            return false;
        }
        let pages = (end - BASE).div_ceil(PAGE) as usize;
        let mut active = true;
        let mut map_live = true;
        let mut allocator_live = true;
        for &event in events {
            match event {
                Event::CpuLeftStack if active => active = false,
                Event::MapUseEnded if map_live => map_live = false,
                Event::AllocatorUseEnded if allocator_live => allocator_live = false,
                Event::FrameReassigned(frame) if frame.is_multiple_of(PAGE) => {
                    let needed = active || map_live || allocator_live;
                    if needed && FRAMES[..pages].contains(&frame) {
                        return false;
                    }
                }
                _ => return false,
            }
        }
        !active && !map_live && !allocator_live
    }

    // Permutations test independence, not possible execution orders of main.rs.
    fn completion_orders() -> [[Event; 3]; 6] {
        use Event::{AllocatorUseEnded as A, CpuLeftStack as C, MapUseEnded as M};

        [
            [C, M, A],
            [C, A, M],
            [M, C, A],
            [M, A, C],
            [A, C, M],
            [A, M, C],
        ]
    }

    #[test]
    fn matching_stack_mappings_cannot_establish_frame_lifetime() {
        let old = stack_root(0x1000);
        let candidate = stack_root(0x9000);
        for offset in [0, 16, PAGE - 16] {
            let start = BASE + offset;
            // Physical reassignment need not change either page table.
            assert!(covers_stack(&old, start));
            assert!(covers_stack(&candidate, start));
            for (slot, frame) in FRAMES.into_iter().enumerate() {
                let outside = offset == 0 && slot == 4;
                let reuse = Event::FrameReassigned(frame);
                for [first, second, last] in completion_orders() {
                    let check = |events: &[Event]| retained_through_last_use(start, events);
                    assert_eq!(check(&[reuse, first, second, last]), outside);
                    assert_eq!(check(&[first, reuse, second, last]), outside);
                    assert_eq!(check(&[first, second, reuse, last]), outside);
                    assert!(check(&[first, second, last, reuse]));
                    // Later reuse cannot erase an earlier violation.
                    assert_eq!(check(&[first, reuse, second, last, reuse]), outside);
                    assert_eq!(check(&[first, second, reuse, last, reuse]), outside);
                }
            }
        }
    }

    #[test]
    fn missing_or_repeated_stack_completion_is_inconclusive() {
        let check = |events: &[Event]| retained_through_last_use(BASE, events);
        for [first, second, last] in completion_orders() {
            let invalid = Event::FrameReassigned(FRAMES[0] + 1);
            assert!(!check(&[invalid, first, second, last]));
            assert!(!check(&[first]));
            assert!(!check(&[first, second]));
            assert!(!check(&[first, first, second, last]));
            assert!(!check(&[first, second, first]));
            assert!(check(&[first, second, last]));
            let outside = BASE + PAGE;
            assert!(!retained_through_last_use(outside, &[first, second, last]));
        }
    }
}
