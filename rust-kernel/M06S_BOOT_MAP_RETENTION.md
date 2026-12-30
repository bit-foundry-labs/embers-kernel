# M06s: Retain the copied boot memory map before paging work

**Status:** Narrow kernel-state/data-retention change; not a page-table implementation or a demonstration of exclusive physical ownership.

## Source-level problem

As of baseline `main` commit `8fdae2bcf4e761333a211282206b08a681e8a319`, `boot_memory::initial_frame_pool` copied up to 128 Limine memory-map entries into a local fixed array, passed the array to `select_boot_pool`, and returned **only** a `FramePool`. The classification array was dropped at function exit. `KernelState` retained the transactional allocator, not the map that was used to choose its original range.

That is adequate for today's single-BSP numerical frame accounting. It is not enough to plan reclamation or an independent authority audit after Limine-owned response pointers may become inaccessible. A numeric `USABLE` region classification is also **not** an authenticated frame capability.

## Bounded change (updated after #155 and #161)

- The kernel owns a single `BOOT_MAP_STORAGE` array in `.bss`. The irreversible boot-pool permit authorizes exactly one mutable copy of up to 128 region entries; the borrow is converted to a shared slice before selection and is never recreated.
- `BootMapSnapshot::from_retained` stores an immutable `&'static [Region]` after checking a nonempty, bounded length. Production selection separately validates the entries. `from_copied_entries` is a host-test-only constructor; it leaks a test copy to obtain a static lifetime.
- `BootPoolSelection` returns the same validated numeric pool and retained slice. `check_boot_memory` returns the allocator and snapshot; `KERNEL_STATE.install` installs the state once in a static `StateSlot`. `run_kernel` receives the sole mutable reference and checks the retained map is nonempty.
- The region values occupy 3,072 bytes of static storage, not an inline array inside `KernelState`. By-value allocator/state construction still has transient stack costs. The independent earlier BIOS measurements in [#155](https://github.com/bit-foundry-labs/embers-kernel/pull/155#issuecomment-8205457438) are not merged-head or whole-program bounds.
- One-shot static installation, retained slice bounds, and QMP writable ELF LOAD/stack non-overlap are covered by #155/#161. Segment containment is not exact symbol identity, physical ownership or candidate-root mapping-survival proof.

## Critical nonclaims

1. **Trust boundary unchanged:** `read_volatile` of nonnull Limine pointers still relies on valid, aligned, initialized, mapped bootloader responses. The memory snapshot is copied **after** this trusted read; it does not authenticate hostile pointers or their provenance.
2. **Memory types aren't authority:** `USABLE` is an input classification, not proof that no conflicting CPU aliases, device DMA mappings, stale TLB entries or externally constructed pools exist. `BootMapSnapshot::from_retained` checks slice length, **not** region geometry; successful *production selection* separately validates geometry through the selector. Limine guarantees `USABLE` (kind 0) and `BOOTLOADER_RECLAIMABLE` (kind 5) entries are disjoint from every entry; **other non-usable kinds can overlap one another**. A retained snapshot is not a globally disjoint partition and must not be used for reclaim/accounting without consumer-specific validation.
3. **No reclamation:** `BOOTLOADER_RECLAIMABLE` and `ACPI_RECLAIMABLE` entries remain **ineligible** for frame allocation. Preserving their metadata does not allow reuse or release any old Limine stack/page tables, firmware structures or in-flight accesses.
4. **No writes or privileged changes:** No frame zeroing, HHDM dereference, page-table construction or `CR3` replacement. This cannot establish safe writable pointer creation or new hardware-enforced address spaces.
5. **Overlap compatibility:** [PR #104](https://github.com/bit-foundry-labs/embers-kernel/pull/104), merged at `dd63164`, updates the selector to reject overlaps involving kind 0 or 5 while permitting overlap among other non-usable kinds. Snapshot consumers must not assume all regions are mutually disjoint.
6. **Value ownership is not physical lifetime:** The copy no longer borrows Limine's memory-map pointer chain, but the values are accessible only while the physical pages and virtual mappings backing their actual storage remain valid. An earlier review of release build `91480b8` found `KernelState` on the inherited, bootloader-reclaimable stack. #155 moved the state and map into kernel statics, but these objects' actual backing and mapping survival, remaining stack use and last-use obligations still require evidence before retirement. Neither a Rust move nor a passing QEMU boot proves reclamation safe.

Limine's upstream [Memory Map feature](https://github.com/limine-bootloader/limine-protocol/blob/trunk/PROTOCOL.md#memory-map-feature) defines the entry types, including usable, bootloader-reclaimable and executable/modules. Its [x86-64 machine-state contract](https://github.com/limine-bootloader/limine-protocol/blob/trunk/PROTOCOL.md#x86-64) gives an initial BSP stack in bootloader-reclaimable memory. Consult these contracts when specifying actual transition lifetime. Compare [seL4's untyped memory capabilities](https://docs.sel4.systems/Tutorials/untyped.html) for authority modeling: Embers' current copy is metadata only.

## Acceptance gates

1. Exact-head Rust format, Clippy, memory/host and both QEMU boot profiles pass; intentional exception modes still work.
2. Independent reviewer confirms all uses of `initial_frame_pool` and `KernelState::new` were updated and that the new retained array does not cross an unintended trust or mutation boundary.
3. Reviewer examines remaining inherited BSP stack pressure from allocator/state construction, including exception paths; distinguish the **3,072-byte static retained data size** from transient stack/storage and compiler-generated move/copy costs. Check stack and object physical backing, aliases and the mapping lifetime required by any future stack or `CR3` transition. A green QEMU boot establishes only the tested boot paths, not a worst-case stack bound or a reclamation proof.
4. The next M06 experiment must demonstrate the **specific** CPU physical translation, permissions, initialization and preservation window for a candidate table frame. Use the [read-only HHDM experiment #83](https://github.com/bit-foundry-labs/embers-kernel/pull/83) as observation, not authority.
5. [Issue #84](https://github.com/bit-foundry-labs/embers-kernel/issues/84) is **closed** following completion of the read-only review work for [#81](https://github.com/bit-foundry-labs/embers-kernel/pull/81) and [#83](https://github.com/bit-foundry-labs/embers-kernel/pull/83). Their observations do **not** authorize a `CR3` change. The active pre-write ownership, backing, and lifetime gates are tracked in [issue #110](https://github.com/bit-foundry-labs/embers-kernel/issues/110); those gates remain open.

**Exit criterion:** The kernel can inspect copied memory classifications after initialization without dereferencing the original Limine memory-map pointer chain. This is a preparatory architectural data-lifetime property, not a new security boundary.
