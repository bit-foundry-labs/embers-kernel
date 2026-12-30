#!/usr/bin/env python3
"""Compile checks for the production frame-pool construction boundary."""
from pathlib import Path
import json
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
memory_path = root / "rust-kernel" / "src" / "memory.rs"


def missing_pool_method(status, stderr, method="pool_mut", associated=False):
    """Accept only rustc's ordinary single missing-method failure."""
    if status != 1:
        return False
    errors = []
    for line in stderr.splitlines():
        try:
            diagnostic = json.loads(line)
        except json.JSONDecodeError:
            return False
        if not isinstance(diagnostic, dict):
            return False
        if diagnostic.get("level") in ("warning", "note", "help", "failure-note"):
            continue
        if diagnostic.get("level") != "error":
            return False
        errors.append(diagnostic)
    # rustc can emit a final uncoded error summarizing the primary error.
    if (len(errors) == 2 and errors[1].get("code") is None
            and errors[1].get("message") == "aborting due to 1 previous error"):
        errors.pop()
    if len(errors) != 1:
        return False
    code = errors[0].get("code")
    message = errors[0].get("message")
    expected = (f"no function or associated item named `{method}`",
                f"no associated function or constant named `{method}`") if associated else (
                    f"no method named `{method}`",)
    return (isinstance(code, dict) and code.get("code") == "E0599"
            and isinstance(message, str) and any(phrase in message for phrase in expected))


def check_diagnostic_filter():
    primary = json.dumps({"level": "error", "code": {"code": "E0599"},
                          "message": "no method named `pool_mut` found"})
    summary = json.dumps({"level": "error", "code": None,
                          "message": "aborting due to 1 previous error"})
    extra = json.dumps({"level": "error", "code": None, "message": "unexpected failure"})
    valid = primary + "\n" + summary
    if not missing_pool_method(1, valid):
        raise SystemExit("rejected expected rustc summary")
    for status, output in [(0, valid), (-9, valid), (101, valid), (1, primary + "\n" + extra),
                           (1, primary + "\n" + primary), (1, valid + "\nmalformed"),
                           (1, primary.replace("pool_mut", "clone")), (1, summary)]:
        if missing_pool_method(status, output):
            raise SystemExit("accepted unexpected compiler result")
    associated = primary.replace("no method named `pool_mut`",
                                 "no function or associated item named `from_pool`")
    if not missing_pool_method(1, associated + "\n" + summary,
                               "from_pool", associated=True):
        raise SystemExit("rejected expected raw constructor diagnostic")
    rust_190 = associated.replace("no function or associated item named",
                                  "no associated function or constant named")
    if not missing_pool_method(1, rust_190 + "\n" + summary,
                               "from_pool", associated=True):
        raise SystemExit("rejected rustc 1.90 associated function diagnostic")
    if missing_pool_method(1, associated + "\n" + summary):
        raise SystemExit("accepted mismatched method diagnostic")
    print("pool_mut: diagnostic controls passed")


check_diagnostic_filter()

with tempfile.TemporaryDirectory() as directory:
    temporary = Path(directory)
    prefix = '#[path = ' + json.dumps(str(memory_path)) + ']\nmod memory;\n'
    cases = [
        ("control", "fn main() { let _ = memory::claim_boot_pool_permit(); }", None),
        ("selector", "fn main() { let _ = memory::choose_pool(&[], 1); }", "E0425"),
        ("permit", "fn main() { let _ = memory::BootPoolPermit { _private: () }; }", "E0451"),
        ("clone", "fn main() { let p = memory::claim_boot_pool_permit().unwrap(); let _ = p.clone(); }", "E0599"),
        ("reuse", "fn main() { let p = memory::claim_boot_pool_permit().unwrap(); let _ = memory::select_boot_pool(p, &[], 1); let _ = memory::select_boot_pool(p, &[], 1); }", "E0382"),
    ]
    for name, body, expected in cases:
        source = temporary / (name + ".rs")
        source.write_text(prefix + body + "\n", encoding="utf-8")
        result = subprocess.run(
            ["rustc", "--edition=2021", "-A", "dead_code", str(source),
             "-o", str(temporary / name)],
            capture_output=True, text=True, check=False,
        )
        if expected is None:
            if result.returncode != 0:
                raise SystemExit("control compilation failed:\n" + result.stderr)
        elif result.returncode == 0 or f"error[{expected}]" not in result.stderr:
            raise SystemExit(name + " did not fail as expected:\n" + result.stderr)
        print(name + ": " + ("compiled" if expected is None else "rejected " + expected))

    # Compile the same Rust caller against a temporary copy of the registry.
    # Only the negative control below changes that copy. No binary is run.
    registry = temporary / "frame_registry.rs"
    original = memory_path.with_name(registry.name).read_text(encoding="utf-8")
    registry.write_text(original, encoding="utf-8")
    probe = temporary / "pool_access.rs"
    probe.write_text(prefix + """
mod frame_registry;

fn access(allocator: &mut frame_registry::TransactionalFrameAllocator<16>) -> &mut memory::FramePool {
    allocator.pool_mut()
}
""", encoding="utf-8")

    def compile_access(*flags):
        return subprocess.run(
            ["rustc", "--edition=2021", "--crate-type=lib", "--emit=metadata",
             "-A", "dead_code", "--error-format=json", *flags, str(probe),
             "-o", str(temporary / "probe.rmeta")],
            capture_output=True, text=True, check=False,
        )

    feature = ("--cfg", 'feature="boot-ownership-smoke"')
    for name, flags in [("normal", ()), ("smoke", feature)]:
        result = compile_access(*flags)
        if not missing_pool_method(result.returncode, result.stderr):
            raise SystemExit(f"expected missing pool_mut in {name} (exit {result.returncode}):\n"
                             + result.stderr)
        print(f"pool_mut: rejected E0599 in {name}")

    # Deliberately restore the removed escape hatch in the isolated copy.
    # Both positive compilations must succeed or the negative test is vacuous.
    registry.write_text(original + """
impl<const N: usize> TransactionalFrameAllocator<N> {
    pub fn pool_mut(&mut self) -> &mut FramePool {
        &mut self.pool
    }
}
""", encoding="utf-8")
    for name, flags in [("normal", ()), ("smoke", feature)]:
        exposed = compile_access(*flags)
        if exposed.returncode != 0:
            raise SystemExit(f"restored pool_mut control failed in {name}:\n" + exposed.stderr)
        print(f"pool_mut: restored escape hatch compiled in {name} as expected")

    registry.write_text(original, encoding="utf-8")
    ledger_prefix = prefix + '\nmod frame_registry;\n#[path = ' + json.dumps(
        str(memory_path.with_name("frame_ledger.rs"))) + ']\nmod frame_ledger;\n'
    probe.write_text(ledger_prefix + """
fn access(allocator: &mut frame_registry::TransactionalFrameAllocator<16>)
    -> Result<frame_ledger::FrameLedger<8>, frame_ledger::LedgerError> {
    frame_ledger::FrameLedger::<8>::from_allocator(allocator)
}
""", encoding="utf-8")
    valid = compile_access(*feature)
    if valid.returncode != 0:
        raise SystemExit("transactional ledger control failed:\n" + valid.stderr)
    print("from_allocator: compiled in smoke")

    probe.write_text(ledger_prefix + """
fn access(pool: &mut memory::FramePool)
    -> Result<frame_ledger::FrameLedger<8>, frame_ledger::LedgerError> {
    frame_ledger::FrameLedger::<8>::from_pool(pool)
}
""", encoding="utf-8")
    raw = compile_access(*feature)
    if not missing_pool_method(raw.returncode, raw.stderr, "from_pool", associated=True):
        raise SystemExit("expected missing raw ledger constructor:\n" + raw.stderr)
    print("from_pool: rejected E0599 in smoke")

    probe.write_text(prefix + """
fn access(pool: &mut memory::FramePool) -> Option<u64> {
    pool.claim()
}
""", encoding="utf-8")
    for name, flags in [("normal", ()), ("smoke", feature)]:
        result = compile_access(*flags)
        if not missing_pool_method(result.returncode, result.stderr, "claim"):
            raise SystemExit(f"expected missing raw claim in {name}:\n" + result.stderr)
        print(f"claim: rejected E0599 in {name}")
