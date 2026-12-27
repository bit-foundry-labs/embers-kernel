# Embers DARH v2: Rust reference and exact decision replay
2026-12-27 | Isolated host experiment on a draft research branch

## What is new
A dependency-free Rust (edition 2021) reference implementation of the v1
physical-frame eligibility predicate and a reproducible exporter of the
48,600 exact synthetic cases from the v1 Python implementation.
The prior abstract and physical-frame Python references remain unchanged.

The exported table has one row per virtual-page backing assignment,
byte interval, candidate mask, and expected decision. Python independently
compares each decision with a physical-frame-set oracle when exporting.
The Rust runner reads each case, independently reconstructs the capture,
checks its own predicate against the recorded decision, rejects duplicate
rows, and checks the final counts. It also includes separate targeted
identity, extent, missing mapping, 4 KiB/2 MiB alias, and malformed range
controls. This is not a Rust port of the entire v0 state machine or of
all v1 negative controls; those Python checks remain in the runner.

## Run
    sh run_crosscheck.sh

Requires Python 3 and rustc with edition 2021 support. The script reruns
both Python references, regenerates the TSV and builds the standalone Rust
runner with warnings denied. It exits 2 if rustc is missing, explicitly
reporting that the Rust phase did not execute. No dependencies or network
downloads are needed if the compiler is installed.

## Verified this turn
- v0 and v1 Python tests passed again.
- Exported 48,600 unique-by-construction decisions; 16,200 eligible and
  32,400 blocked. SHA-256 recorded in run-status.txt.
- Rust source and the fixture runner are prepared but **not compiled,
  formatted using rustfmt, or executed**: the local environment lacks rustc,
  cargo, and rustfmt. Do not claim Rust equivalence until an exact run passes.
- The dedicated host CI job uses the project's pinned 1.90.0 toolchain and
  preserve exact source/fixture identity, compiler output and results.

## Evidence boundaries
All addresses and capture labels are synthetic. Capture identity,
completeness, sealed admission and revision freshness are assumed inputs,
not a trusted kernel observer. The 36–52-bit modeled physical width and
4 KiB/2 MiB leaves are not validated CPU capabilities. No live PTE walk,
stack-capacity bound, runtime retirement, or ownership is established.
The direct root frame is always included as a dependency, not the full
live page-table hierarchy. A permit authorizes only a review of an
abstract candidate; there is no release operation.

Next: compile and run the exact Rust artifact in a suitable CI environment,
address any discrepancies, then separately model atomic freshness and
publication in TLA+. M06 section D remains blocked. No device testing,
stack switch, page-table writes, or reclamation are authorized.
