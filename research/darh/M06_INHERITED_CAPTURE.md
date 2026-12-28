# M06 C: independent inherited-root capture (review-only)

This is an experimental acquisition alongside, not a replacement for, the
existing QMP gate. No guest/production code changes. It never writes guest
memory, changes CR3 or page tables, switches stacks, or authorizes
reclamation. #110 Section D remains blocked.

## What is collected

- Exact default release ELF bytes, private ISO copy checked against
  embedded ELF, ISO/ELF/firmware SHA-256, QEMU version, CPU, RAM and
  pinned checkout/toolchain/Limine archive identity. Two launches per
  lane, with fresh QEMU UUID, private QMP socket and serial ring buffer.
- The same QMP connection drains the ring (base64), observes READY,
  stops the VM, drains again and checks UUID, CR3, paging mode and stable
  pause/registers. No external serial input is accepted. The command/
  response transcript, exact serial bytes, registers, table pages and
  bounded metadata reads are retained separately. This is trusted-host
  provenance, not cryptographic attestation: a malicious host can forge
  the complete transcript, and identical raw bytes cannot be distinguished
  offline. Ring wrap before polling cannot be detected by QMP alone;
  the controlled one-MiB capacity, short poll interval and strict marker/
  metadata checks are mitigations, not a lossless-stream proof.
- Walk every present entry reachable from this four-level root; raw
  table pages are deduplicated but separate VA paths retained, with
  4 KiB, 2 MiB and 1 GiB leaves, ancestor-cycle/cross-level-reuse,
  RAM/table and visit/leaf budgets, MAXPHYADDR selected-field and huge
  alignment checks. Leaf physical ranges outside RAM are *listed*, not
  dereferenced (e.g. MMIO). Effective RW/user/NX chain bits are recorded;
  this is not complete architectural reserved-bit, PAT, protection-key,
  SMEP/SMAP, CPU capability, TLB, or effective-access validation.
- Independently derive virtual LOAD extents with readelf and exact
  descriptor/IST/request symbols with nm. Read the live Limine
  executable-address response via its ELF request symbol, using the
  repr(C) layout in boot_addresses.rs, and compare every LOAD byte
  interval against its independently derived backing, then against
  serial's reported bases. The address response is a shared bootloader
  authority, not independent physical ownership. Read the live map
  header, pointer array and every entry (bounded by MAX_BOOT_REGIONS=128
  from memory.rs), enforce selected range/overlap invariants, derive
  the initial numeric pool's extent from select_pool (not current cursor
  or actual available count), and record physical aliases for each
  listed role interval. Record early and paused RSP eight-byte samples,
  not stack allocation endpoints or a complete KernelState lifetime.
- Reject two cross-launch envelope substitutions even if layouts are
  identical; record actual root/layout/serial equality rather than
  declaring each pair same-layout without measurement. Fixtures include
  an explicitly byte-identical, same-root foreign launch, zero UUID,
  wrong root/digest/order, shared-table aliases, large leaves and malformed
  tree entries. No external log relabeling path exists.

## Reproduction and evidence boundary

    python3 research/darh/m06_inherited_capture.py --self-test

Local run: 5 positive checks and 12 negative controls passed; Python
syntax compilation passed. Rust, xorriso and QEMU were unavailable in
the local executor. Live capture is attempted separately in the #150-only
DARH workflow, default build on max/qemu64 x BIOS/OVMF (eight launches
if all lanes complete). The workflow retains failed-capture artifacts.
Do not count planned jobs as results; see exact-head PR evidence.

Independent Python is used for verification/acquisition beside the
existing Rust inventory checker, not as an implementation or runtime
authority (CONTRIBUTING.md). QMP framing and serial paging validation are
reused; traversal, binutils extents, boot response decoding and acquisition
are separate. Raw table graphs are bounded under one pause; no capture
asserts ownership, future access, or global quiescence.

## Outstanding before C/D exit

The graph is not a complete inventory of *live owners*. Still identify
the actual full inherited stack allocation, retained KernelState/map
storage and last use through source/ABI plus independent backing; enumerate
all remaining bootloader dependencies and their ownership, validate
descriptor register targets/IST top and fault routes, classify all aliases
including table-frame overlaps and pool/owner intervals, and confirm
full CPU architectural format constraints. Require the actual per-launch
remaining pool budget, feature/149-specific and UEFI exception coverage,
and consistency under exactly the proposed (not yet implemented) handoff.
No old/new-root comparison or hardware test has been performed by this
collector. Same-launch QEMU observations are not physical proof.
