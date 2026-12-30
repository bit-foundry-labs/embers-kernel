# M06: Feature-only owner census

Refs #110, #149, #150, and #151. This experiment is independent of the
unmerged research branches; baseline main is
`cdb2507fc051ebd367aad70871508d08f5313574`.

## Baseline allocation path audit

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

## Consolidated feature path

The first census revision demonstrated the split. The follow-up removes
`TransactionalFrameAllocator::pool_mut` and gates the raw single-frame
claim and standalone ledger-from-pool constructor to host tests only.
The feature's `FrameLedger::from_allocator` now validates its capacity and
reserves its complete backing through the transaction, under the numeric
smoke-backing label 3. Each slot is derived from that checked run. No API
constructs a live smoke ledger from a caller-supplied reservation record.
If the pool or registry cannot accommodate the run, neither is advanced.

The retained registry now records both the two-page boot owner and the
eight-page smoke backing. A new temporary ledger receives a new range; the
prior backing is not reused. Dropping the ledger never releases the range.
Individual slot assignments and quarantine status still disappear when the
fixture-local ledger drops. The retained backing record is therefore a
conservative numeric reservation, not a persistent per-slot owner table,
proof of quiescence or an access capability.

## Observation and expected result

The feature-only getter reads the live ledger slot fields before its
destruction. The guest emits physical number, generation, state and active
owner for all eight slots. Quarantined slots have no active owner, not a
claim that prior access has drained. After moving KernelState, the guest
reports all 16 persistent registry slots (including empty entries) and
remaining pool pages. The normal build and default reservation policy
are unchanged; the optional smoke now records its backing transactionally.
No unsafe code, physical frame access or reclamation is introduced.

The independent host serial checker verifies an exact, ordered census
against the initial claim addresses and pre-smoke remaining count. For a
pool beginning at B and initially holding P pages:

| Accounting domain | Expected pages |
| --- | ---: |
| Persistent registry: owner 1 | 2 |
| Persistent registry: smoke backing label 3 | 8 |
| Within smoke backing: quarantined | 1 |
| Within smoke backing: owned by 2 | 1 |
| Within smoke backing: available | 6 |
| Numeric pool tail after the smoke | P - 10 |

The three per-slot rows partition the eight-page backing, not additional
allocated pages. The registry records ten numeric pages in total after the
test. This check relies on guest-reported fields and initial claims; it is
not independent raw-memory observation. A separate same-launch QMP capture
and raw-map comparison would be required for stronger evidence. The
current M04 CI uses BIOS/max only.

## Validation

```sh
python3 scripts/check_ownership_smoke.py --self-test
python3 scripts/check_ownership_smoke.py build/m04-serial.log
```

The original observation revision (`7a71e326`) passed all four
workflows and its live BIOS/max census: two registered pages, eight
unregistered temporary ledger pages, and 65,069 remaining numeric pages.
The revised local serial self-test accepted two positive reports and
rejected 20 altered reports, including missing, incorrect-owner,
undersized and overlapping backing records. Following @crichalchemist's
review, the current serial self-test rejects 32 altered reports and accepts two
positive controls, including additional extent, marker and scalar checks.
Python compilation and whitespace checks passed. The host tests preserve all 256 quarantine
subsets and the independent overlapping-pool negative control, and add
backing retention after drop, capacity/registry rejection atomicity and
nonoverlapping backing for separate ledgers. Rust/QEMU are not installed
locally; fresh CI must confirm these tests, formatting, compilation and
the new live census. The existing M04 assertions and gates remain intact.

Keep #110 Section D blocked. No full owner inventory, mapping survival,
memory-ordering, hardware authority or stack retirement has been proved.

## Constructor verification extension

The existing allocator proofs do not by themselves verify how the feature-only
ledger constructs its slots. The new standalone bounded harness imports the
actual `FrameLedger::from_allocator`, the transactional allocator and the pool
selector. It uses a single real boot permit per harness and synthetic aligned
eligible map intervals at a low address and near the numeric `u64` limit.

Eight symbolic harnesses cover capacities 0, 1, 8 and 33, available pool pages
0–33, and a full registry. Four disjoint eight-frame harnesses (16 registry
slots) partition the 68 input combinations by low/high address domain and
admission/exhaustion outcome. The initial broad unwind bound of 40 caused
substantial standard-library iterator expansion; the final harness-specific
bounds are 5, 10 and 12. Symbolic indices check all in-range slots; unwinding
assertions remain enabled. The 32-slot capacity is tested concretely rather than
claimed as a symbolic proof. The registry traversal is an explicit bounded scan
of the same prefix, preserving order and rejecting overlap before mutation.
The contract checks exact success/failure classification, initial slot numbers,
generations and states, retained backing after the ledger leaves scope, and
subsequent reservation boundaries. The separate mutation maps every slot to
the same frame in a temporary copy and must fail the specific slot assertion.

From the repository root, use the pinned Kani 0.68.0 installation:

```sh
RUSTFLAGS='--cfg=feature="boot-ownership-smoke"' kani rust-kernel/research/kani_ledger_backing.rs
python3 rust-kernel/research/kani_ledger_negative_control.py
```

The memory workflow also compiles the actual constructor with ordinary Rust
and checks the complete 408-case fixture matrix (six configurations, 34
available-page counts, two address domains), one process per boot permit.
It checks every slot and the aggregate available/quarantined counts.
This is exhaustive over the stated finite fixture, not all possible maps. These harnesses do not establish physical eligibility, mapping
authority, actual RAM at high numeric addresses, concurrent execution safety,
or reclamation. CI results must be recorded at the evaluated revision before
claiming that the bounded proof or mutation passed.
