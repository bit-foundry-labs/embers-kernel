"""Replay #149's exact host checker using synthetic words, never a guest.

Pass a directory containing the three exact Python source blobs from
6a609415c47c6e62cf40ef5febd11963652b3328. No source is downloaded or changed.
"""
import hashlib
from itertools import product
from pathlib import Path
import sys
from types import ModuleType

BLOBS = {
    "check_active_pte_qmp.py": "e7cdb34ac083b47ff1824149dc109cd36eb6f6df",
    "check_elf_loads.py": "d55af59fbdb29be753508f242d0995b7337f6c4a",
    "check_paging_snapshot.py": "f0d31d1cfd4ddd98919dca3d09e540298803f1b6",
}

def exact_checker(directory):
    directory = directory.resolve()
    verified = {}
    for name, expected in BLOBS.items():
        raw = (directory / name).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if actual != expected:
            raise ValueError(f"wrong exact blob: {name}")
        verified[name] = raw
    # Execute verified bytes directly, not a potentially stale .pyc cache.
    for name in ("check_elf_loads.py", "check_paging_snapshot.py", "check_active_pte_qmp.py"):
        module = ModuleType(name[:-3])
        module.__file__ = str(directory / name)
        sys.modules[module.__name__] = module
        exec(compile(verified[name], module.__file__, "exec"), module.__dict__)
    return module

def exercise(checker):
    direct = 0xffff800000000000
    base = direct + 0x100010
    entry = base + 65536 - 8
    top = entry + 8
    root = 0x1000
    counts = [0, 0]
    def probe(post, state, size, words):
        text = (
            f"BOOTSTACK: kind-5 pages outside initial pool = 0x{17:016x}\n"
            f"BOOTSTACK: entry RSP = 0x{entry:016x}\n"
            f"BOOTSTACK: minimum base = 0x{base:016x}\n"
            f"BOOTSTACK: post-init RSP = 0x{post:016x}\n"
            f"BOOTSTACK: local state base = 0x{state:016x}\n"
            f"BOOTSTACK: local state bytes = 0x{size:016x}\n"
            f"ADDRESS: HHDM offset = 0x{direct:016x}\n"
            f"PAGING: observed BSP RSP = 0x{entry-32:016x}\n"
        )
        return checker.inspect_entry_window(
            text, f"RSP={entry:016x}", entry, root, words.__getitem__, 40)

    for huge in (False, True):
        words = {0x1800: 0x2003, 0x2000: 0x3003, entry-direct: 0}
        if huge:
            words[0x3000] = 0x83
        else:
            words[0x3000] = 0x4003
            for i in range(17):
                words[0x4800 + 8*i] = (0x100000 + 4096*i) | 3
        posts = [base, base+1, base+7, base+8, base+9, entry-7320,
                 entry-8, entry-1, entry, entry+8]
        for post in posts:
            states = [base, base+8, post-1, post, post+1,
                      top-3672, entry-1, entry, entry+1]
            for state in sorted(set(states)):
                sizes = {0, 1, 8, 3616, (1<<64)-1}
                if state <= entry:
                    sizes.update((entry-state, entry-state+1))
                for size in sorted(sizes):
                    # Independent half-open extent oracle. A positive result
                    # says only that the *reported* geometry fits the window.
                    expected = (post % 8 == 0 and base+8 <= post <= entry
                                and post <= state < entry and 0 < size
                                and state+size <= entry)
                    try:
                        result = probe(post, state, size, words)
                    except ValueError as error:
                        assert ("RSP outside minimum stack" in str(error)
                                or "local state outside live bootstrap stack" in str(error)), error
                        actual = False
                    else:
                        assert result == (entry, base, 17, top-post, top-state, size)
                        actual = True
                    assert actual == expected, (huge, post, state, size)
                    counts[0] += 1
                    counts[1] += actual
        # Both fits are deliberately accepted: an underreported one-byte size
        # and alternate in-range base cannot be disproved by geometry alone.
        probe(top-7328, top-3672, 3616, words)
        probe(top-7328, top-3672, 1, words)
        probe(top-7328, top-4000, 3616, words)

    print(f"Exact #149 checker geometry: {counts[0]} cases; "
          f"{counts[1]} fit, {counts[0]-counts[1]} rejected")
    print("Two leaf sizes; 6 acceptance witnesses including underreported size "
          "and alternative in-range base. Geometry is not provenance or capacity.")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: m06_probe_boundary.py DIRECTORY_WITH_EXACT_149_SCRIPTS")
    exercise(exact_checker(Path(sys.argv[1])))
