# M06: Feature-only owner census

Refs #110, #149, #150, and #151. This experiment is independent of the
unmerged research branches; baseline main is
`cdb2507fc051ebd367aad70871508d08f5313574`.

## Allocation path audit

Reviewed all 14 Rust kernel source files at that baseline. The live
normal-boot path constructs one `FramePool` through
`boot_memory::initial_frame_pool` and the private, irreversible production
permit in `memory.rs`. The second issuance attempt must fail. The pool
moves into `TransactionalFrameAllocator<16>`; its initial reservation is
two pages, owner 1. The registry and copied map move into `KernelState`.
`KernelState::reserve` forwards to the transactional allocator but is not
called by the current normal boot path. The normal path does not execute
the M05 smoke ledger.

There is a deliberate alternative path in the optional
`boot-ownership-smoke` feature:

- `pool_mut` borrows the same pool and `FrameLedger<8>::from_pool` claims
  eight further pages without inserting a persistent registry entry.
- The first two smoke slots become owned by 1 and 2, then the first
  slot is permanently quarantined for the lifetime of that ledger.
- The six other slots remain available *inside that temporary ledger*.
  When the smoke function returns, it drops the ledger, but the shared
  pool cursor remains advanced. None of its eight pages is reissued.
- The existing shared-pool host tests intentionally exercise this split.
  The direct registry insertion API is numeric bookkeeping only; its
  public records are not authority. The standalone BootPoolGate and
  test-only overlapping pools do not constitute a second live allocator.

This is not a newly discovered production allocation bug. It is an
existing test-only partition with no retained ownership record for eight
consumed pages. Treating the final persistent registry as complete would
be wrong for this feature. A future authority design should either cordon
this path as a fixture or represent its allocation explicitly through the
transactional authority before using it for real work.

## Observation and expected result

The feature-only getter reads the live ledger slot fields before its
destruction. The guest emits physical number, generation, state and active
owner for all eight slots. Quarantined slots have no active owner, not a
claim that prior access has drained. After moving KernelState, the guest
reports all 16 persistent registry slots (including empty entries) and
remaining pool pages. No allocation behavior, default boot policy,
unsafe code, physical frame access or reclamation is changed.

The independent host serial checker verifies an exact, ordered census
against the initial claim addresses and pre-smoke remaining count. For a
pool beginning at B and initially holding P pages:

| Accounting domain | Expected pages |
| --- | ---: |
| Persistent registry: owner 1 | 2 |
| Feature-local ledger: quarantined | 1 |
| Feature-local ledger: owned by 2 | 1 |
| Feature-local ledger: available | 6 |
| Numeric pool tail after the smoke | P - 10 |

The eight smoke pages are absent from the retained registry, not free
physical memory. This check relies on guest-reported fields and initial
claims; it is not independent raw-memory observation. A separate
same-launch QMP capture and raw-map comparison would be required for
stronger evidence. The current M04 CI uses BIOS/max only.

## Validation

```sh
python3 scripts/check_ownership_smoke.py --self-test
python3 scripts/check_ownership_smoke.py build/m04-serial.log
```

Local self-test accepted two positive reports and rejected 16 altered
reports (missing, duplicate, reordered, wrong owner/generation, incorrect
frame, wrong registry extent, unexpected registry entry, incorrect
remaining count, incorrect initial claims, missing READY, wrong phase
and unexplained record). Python compilation, workflow YAML and whitespace
checks passed. Rust/QEMU are not installed locally; the new host getter
test, compilation, formatting and live feature boot must pass fresh CI.
The existing M04 assertions and gates remain intact.

Keep #110 Section D blocked. No full owner inventory, mapping survival,
memory-ordering, hardware authority or stack retirement has been proved.
