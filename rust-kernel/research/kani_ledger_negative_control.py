#!/usr/bin/env python3
"""Check Kani detects repeated ledger-slot physical numbers in a temporary copy."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HARNESS = "actual_eight_frame_smoke_constructor"
CORRECT = "slot.physical = backing.start + index as u64 * PAGE_BYTES;"
BROKEN = "slot.physical = backing.start;"
EXPECTED = "ledger slot must match reserved backing"


def main():
    with tempfile.TemporaryDirectory(prefix="embers-kani-ledger-mutant-") as dirname:
        root = Path(dirname)
        (root / "src").mkdir()
        (root / "research").mkdir()
        for name in ("memory.rs", "frame_registry.rs", "frame_ledger.rs"):
            shutil.copy2(REPO / "rust-kernel" / "src" / name, root / "src" / name)
        proof = root / "research" / "kani_ledger_backing.rs"
        shutil.copy2(REPO / "rust-kernel" / "research" / proof.name, proof)
        ledger = root / "src" / "frame_ledger.rs"
        original = ledger.read_text(encoding="utf-8")
        if original.count(CORRECT) != 1:
            raise RuntimeError("Expected exact ledger slot assignment not found")
        ledger.write_text(original.replace(CORRECT, BROKEN), encoding="utf-8")

        result = subprocess.run(
            ["kani", str(proof), "--harness", HARNESS],
            cwd=REPO,
            env={**os.environ, "RUSTFLAGS": '--cfg=feature="boot-ownership-smoke"'},
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
        report = result.stdout
        failures = [line for line in report.splitlines() if "Failed Checks:" in line]
        if (
            result.returncode == 0
            or "VERIFICATION:- FAILED" not in report
            or "- Status: FAILURE" not in report
            or f"Checking harness verification::{HARNESS}" not in report
            or not failures
            or not all(EXPECTED in line for line in failures)
        ):
            print(report[-10000:])
            raise RuntimeError("Expected a ledger slot geometry assertion failure")
        print("PASS: Kani rejected duplicate physical slot numbers")


if __name__ == "__main__":
    main()
