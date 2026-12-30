# M06 synthetic same-launch comparison

This host-only experiment for #110 uses #151 at
`c4c5e9554568578d97b9da4e0997fcca04709108`. That revision already includes
the [#152 census](../../scripts/check_ownership_smoke.py). The Python fixture
combines two existing independent host checks without duplicating the census
parser or adding a runtime dependency. No guest runs in this experiment.

## What establishes the expected launch?

The synthetic supervisor fixes a nonzero VM UUID and positive boot number
**before** reading any report. The host attributes each observation separately
at collection. The comparison never infers the expected launch from agreement
among reports. The fixed UUIDs are test constants.

A real collector would need to bind a fresh launch to a specific VM process
and its private capture channels, then maintain that binding through the last
read. The [inherited capture](M06_INHERITED_CAPTURE.md) describes the UUID,
private QMP connection, serial drain and paused-state checks. A UUID can stay
constant across a reset. The host must independently exclude or observe resets,
invalidate the old capture and start a fresh one for a new boot. If continuity
is uncertain, supply no expected identity and reject the comparison. A guest
echo or a hash of the reports cannot establish this binding. Identical bytes
with false host attribution remain indistinguishable. This fixture models the
collector assumption and does not authenticate it.

## Reproduce from the repository root

```sh
python3 -B -S -E research/darh/m06_ghost_ownership.py
python3 -B -S -E scripts/check_ownership_smoke.py --self-test
python3 -B -S -E research/darh/m06_same_launch.py
```

The fixture pairs a decoded one-span map with a reported pool and initial
claims, temporary ledger, retained registry and partial protected inventory.
It uses the hand-specified serial fixture in #152. Both checks read the same
claims. The [numeric comparison](m06_ghost_ownership.py) checks the full pool
and the 30-page remainder before smoke. The census checks slot order, frames,
state, generation, ownership, transition markers and the retained remainder.
Eight temporary slots describe the same eight pages as the retained backing.
The backing label does not replace per-slot owners.

| Synthetic control | Expected | Observed on Python 3.9.6 and 3.14.7 |
| --- | --- | --- |
| A against A and B against B | Accept both | 2 boot + 8 backing + 22 remaining = 32 |
| Switch any of five observations to B, keeping A fixed | Reject all | 31 of 31 rejected |
| Repeat with the same UUID and a later boot | Reject all | 31 of 31 rejected |
| Missing or ambiguous identity, missing, duplicate or reordered observation | Reject | Rejected |
| Missing protected role or overlap in the unclaimed tail | Reject | Rejected |
| Valid 33-page census paired with the 32-page map | Reject | Rejected at claim conservation |
| Duplicate ledger slot or charge eight pages twice | Reject | Rejected at census comparison |

Each set of 31 includes a ledger-only swap and a complete foreign capture.
All non-identity fields stay identical in these substitutions. A negative
control must fail for its expected reason. The model handles this fixed
synthetic layout only. It establishes neither complete physical ownership
nor reclamation authority. Section D remains open.
