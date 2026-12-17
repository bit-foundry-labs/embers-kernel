#!/usr/bin/env python3
"""Compile checks for the production frame-pool construction boundary."""
from pathlib import Path
import json
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
memory_path = root / "rust-kernel" / "src" / "memory.rs"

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

    smoke = compile_access("--cfg", 'feature="boot-ownership-smoke"')
    if smoke.returncode != 0:
        raise SystemExit("smoke pool_mut control failed:\n" + smoke.stderr)
    print("pool_mut: compiled with boot-ownership-smoke")

    normal = compile_access()
    if normal.returncode == 0:
        raise SystemExit("pool_mut unexpectedly available without boot-ownership-smoke")
    diagnostics = [json.loads(line) for line in normal.stderr.splitlines()]
    errors = [d for d in diagnostics if d.get("level") == "error" and d.get("code")]
    if (len(errors) != 1 or errors[0]["code"]["code"] != "E0599"
            or "no method named `pool_mut`" not in errors[0]["message"]):
        raise SystemExit("expected missing pool_mut method:\n" + normal.stderr)
    print("pool_mut: rejected E0599 without boot-ownership-smoke")

    guard = '#[cfg(feature = "boot-ownership-smoke")]'
    lines = original.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines[:-1])
               if line.strip() == guard and lines[i + 1].lstrip().startswith("pub fn pool_mut(")]
    if len(matches) != 1:
        raise SystemExit("expected one feature guard immediately before pool_mut")
    del lines[matches[0]]
    registry.write_text("".join(lines), encoding="utf-8")
    exposed = compile_access()
    if exposed.returncode != 0:
        raise SystemExit("unguarded pool_mut control failed:\n" + exposed.stderr)
    print("pool_mut: guard removal exposed the method as expected")
