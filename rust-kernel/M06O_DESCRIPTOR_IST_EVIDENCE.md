# M06o: Read-only live descriptor and IST1 mapping evidence

**Scope:** An opt-in x86-64/QEMU experiment under Limine's inherited CR3. It does not construct or install page tables or switch RSP. Normal boot shares one change with it: the segment and task register loads in `install` now tell the compiler that they access memory. The default ELF was byte-identical before and after that change.

## Guest observation

The `descriptor-evidence` feature runs after GDT/TSS/IDT installation on the single bootstrap CPU. It samples GDTR and IDTR via `SGDT`/`SIDT` and the task register selector via `STR`. The observed GDT/IDT bases and limits must match the kernel statics; the selector must be the installed TSS selector. A raw unaligned read of TSS.IST1 must equal the top of the private 16 KiB double-fault stack.

Only this opt-in feature reports the start and length of the four live objects: GDT (40 bytes), IDT (4096 bytes), TSS (104 bytes), and IST1 (16384 bytes). A mismatch emits ERROR and halts, not READY. The host check then fails at once and prints that line.

## Host mapping checks

`scripts/check_descriptor_qmp.py` validates exactly one complete, noncontradictory descriptor report. It rejects unexpected selectors, noncanonical or overflowing addresses, sizes that differ from the compiled layout, and any extent outside the matching ELF's RW PT_LOAD segment. In the paused CPU, CS, DS, ES and SS must hold the installed selectors, and FS and GS must be null.

The four reported byte ranges must be disjoint. Adjacent ranges and distinct objects on a shared page are allowed. The self-test checks all six pairs, one-byte overlaps, exact adjacency and a missing final page for each range. These checks cannot detect aliases outside this inventory.

It independently derives the segment's physical candidate using the feature ELF and that guest's Limine-reported executable bases. Once a QEMU guest reaches READY, the host pauses it and compares the live CPU's CR3 with the serial observation. For each descriptor extent, it walks the inherited four-level 4 KiB page tables at the first byte, every crossed page boundary, and the final byte. Every translated address must match the expected physical candidate and each PTE chain must allow writes. At least one level must clear U/S for every page, including the final partially occupied page. A user-accessible chain fails the check.

With EFER.NXE required by the paging preflight, any NX bit along a translation disables execution. The log counts distinct NX and executable pages per object. Execution permission is reported only. This does not enforce W^X or exclude a second alias with different permissions.

The double-fault IST buffer is only **16-byte aligned**. A 16 KiB interval can therefore intersect **five** pages rather than four. The checker calculates the actual intersection count instead of assuming four aligned pages.

After the mapping walk, the checker follows the route that a double fault takes to IST1. The TR base and limit cached by the emulated CPU must describe the reported TSS. Vector 8 must be a present DPL0 interrupt gate that selects IST1, with its handler inside the RX segment. Byte 36 of the TSS must hold the top of IST1. The offsets and gate bits are literals in the checker, so a wrong constant or field order in the guest cannot satisfy its own check.

A host-only self-test covers malformed and duplicated reports, wrong selector and TSS length, noncanonical and truncated ranges, bad physical mappings, missing PTEs, read-only PTEs at every level, and wrong TR, vector 8 and TSS.IST1 values. The boot workflow requires this feature on both `max` and `qemu64` CPU profiles; existing fault, stack and ELF checks remain in place.

## Evidence limits and next dependency

This proves only the reported numeric state and the observed inherited memory translations in disposable QEMU. `STR` does not expose the hidden TR cache. The host check reads the cached base and limit from QEMU's register dump, which describes the emulated CPU and not hardware. The evidence does not establish the *complete* Limine entry-stack extent, global alias freedom, all reserved bits, independently authorized physical frames, mapping lifetimes under replacement tables, hardware interrupts under a new CR3, or DMA isolation.

PR #66 closed unmerged. The transition remains blocked under issue #110. A separate stage needs complete live-stack provenance and a reviewed physical-frame ownership and mapping construction mechanism before any actual CR3 transition.
