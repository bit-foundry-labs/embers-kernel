#!/usr/bin/env python3
"""Independent, SHA-pinned RSP/control-flow audit of archived ELFs.

Not a general x86 decoder or memory-safety proof. Uses GNU objdump and nm;
manual target resolutions are valid only for the pinned bytes. No guest.
"""
import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

HASHES = {
    "post-155-default": "726cda50805e42a77f7676df02f52091be8f4041f58fdcf1ff0434e411c6bd69",
    "default": "80a96547350725d215f3e8fa28cbb8048012d5d38006496779980005771b86c3",
    "descriptor-evidence": "3ddef9f253ecaa0955525f9fbcd622cdfcc73baadb43c3d7ace7d52e0cc9e804",
    "fault-df": "33de4a065c1c70f77a0563ee9f714b967d8d4ea73b86f43f7d32f17fbed39a73",
    "fault-nx-exec": "74c16e5be171428593342d6550003556c957cfb92ba1149922c27ba2ecc59f7e",
    "fault-pf": "475e0f10a3dc7c3e3422fd45f912ef7b1879a0ea0dd3c8edbfb31f09d7d30984",
    "fault-ro-write": "344696923562c48ba917065f9664cd748ec3cbff28d1e9d972fa0804e32ccf19",
    "fault-ud": "fcd0d56a82bceed8dbaf846ce6319f78cb9e7396be70551e34dda36359ad95d7",
    "transition-stack-smoke": "798695d92a5507d838d69cc91aa5c5a188358ea882902f56efcaa56cbe8e82e9",
    "probe-149": "cea8e6f4cb523229b905ae4ffd55baf5a75754de2447228a559e2a9a65c371f8",
}
ORDINARY = set("adc add and bt cli cmovae cmovb cmove cmp cpuid cs data16 dec hlt in inc lea lgdt lidt lock ltr mov movabs movzx neg nop or out rdmsr rep seta setae setb sete setne sgdt shl shr sidt str sub test xchg xor".split())
CONDITIONAL = set("ja jae jb je jne js".split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Image:
    def __init__(self, profile, path):
        self.profile = profile
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == HASHES[profile], "ELF digest mismatch")
        self.data = data
        require(data[:6] == b"\x7fELF\x02\x01", "not ELF64 little-endian")
        self.entry, phoff = struct.unpack_from("<QQ", data, 24)
        phentsize, phnum = struct.unpack_from("<HH", data, 54)
        require(phentsize == 56 and phnum == 3, "unexpected program headers")
        self.loads = []
        for i in range(phnum):
            typ, flags, off, va, _, size, mem, _ = struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize)
            require(typ == 1 and size <= mem and off + size <= len(data), "bad LOAD")
            self.loads.append((va, size, off, flags))
        asm = subprocess.check_output(["objdump", "-d", "-C", "-M", "intel", "--no-show-raw-insn", str(path)], text=True)
        self.ins = {}
        for line in asm.splitlines():
            match = re.match(r"^([0-9a-f]+):\s+(\S+)(?:\s+(.*))?$", line)
            if match:
                address, op, args = match.groups()
                self.ins[int(address, 16)] = (op, args or "")
        addresses = sorted(self.ins)
        self.next = dict(zip(addresses, addresses[1:]))
        self.prev = dict(zip(addresses[1:], addresses))
        nm = subprocess.check_output(["nm", "-n", "-C", str(path)], text=True)
        self.sym = {}
        for line in nm.splitlines():
            match = re.match(r"^([0-9a-f]+) [tT] (.*)$", line)
            if match:
                self.sym[match[2]] = int(match[1], 16)
        self.indirect = self.resolve()

    def read(self, address, length, flags=None):
        matches = [(off + address - va, pf) for va, size, off, pf in self.loads
                   if va <= address and address + length <= va + size]
        require(len(matches) == 1, f"not uniquely file-backed: {address:x}")
        off, pf = matches[0]
        require(flags is None or pf == flags, "unexpected LOAD flags")
        return self.data[off:off + length]

    def word(self, address, flags=None):
        return struct.unpack("<Q", self.read(address, 8, flags))[0]

    def resolve(self):
        out = {}
        for pc, (op, args) in self.ins.items():
            if op not in ("call", "jmp", "retfq"):
                continue
            if re.match(r"^[0-9a-f]{16}\b", args):
                continue
            if op == "retfq":
                a = self.prev[pc]
                b = self.prev[a]
                c = self.prev[b]
                require(self.ins[a] == ("push", "rax") and self.ins[c] == ("push", "0x8"), "far return pushes changed")
                require(self.ins[b][0] == "lea" and re.search(r"# " + f"{self.next[pc]:x}" + r"\b", self.ins[b][1]), "far return target changed")
                out[pc] = (self.next[pc],)
            elif op == "call":
                if args.startswith("QWORD PTR [rip+"):
                    source = args
                else:
                    require(args in ("rbp", "r15"), f"unsupported call register {args}")
                    # Reviewed straight-line GOT loads; at most twelve prior
                    # instructions, no register redefinition between load/call.
                    at = pc
                    for _ in range(12):
                        at = self.prev[at]
                        aop, aargs = self.ins[at]
                        if aop == "mov" and aargs.startswith(args + ",QWORD PTR [rip+"):
                            source = aargs
                            break
                        require(not aargs.startswith(args + ",") and aop not in CONDITIONAL | {"jmp", "ret", "retfq"}, "call definition changed")
                        require(aop != "call" or aargs == args, "intervening call changed")
                    else:
                        raise ValueError("missing GOT load")
                got = re.search(r"# ([0-9a-f]{16})\b", source)
                require(got is not None, "missing GOT address")
                target = self.word(int(got[1], 16), 6)
                require(target == self.sym["memcpy"], "indirect call not static memcpy")
                out[pc] = (target,)
            elif args == "QWORD PTR [rax*8-0x7fffcf28]":
                # Compiler assumes valid returned BootMapError discriminant.
                # Five entries for the five distinct outer error destinations.
                out[pc] = tuple(self.word(0xffffffff800030d8 + 8*i, 4) for i in range(5))
            elif args == "QWORD PTR [rax*8-0x7fffcf00]":
                # Reporter explicitly bounds the unsigned table index to 0..8.
                out[pc] = tuple(self.word(0xffffffff80003100 + 8*i, 4) for i in range(9))
            elif args == "rbx" and self.profile == "fault-nx-exec":
                # Reviewed probe loads RBX with the non-executable data address;
                # bytes at that target encode UD2 if NX is ineffective.
                require(self.read(0xffffffff80005000, 2, 6) == b"\x0f\x0b", "NX canary changed")
                out[pc] = ()
            else:
                raise ValueError(f"unsupported transfer {pc:x} {op} {args}")
            require(all(t in self.ins for t in out[pc]), "unmapped target")
        return out


def walk(image, start, initial, observe=None):
    queue = [(start, initial, ())]
    seen = set()
    reachable = set()
    calls = set()
    faults = set()
    peak = (initial, start, ())
    while queue:
        pc, depth, stack = state = queue.pop()
        if state in seen:
            continue
        require(len(seen) < 100_000 and 0 <= depth <= 65536 and len(stack) <= 16, "review exploration limit")
        seen.add(state)
        reachable.add(pc)
        if depth > peak[0]:
            peak = (depth, pc, stack)
        op, operands = image.ins[pc]
        args = operands.split("#", 1)[0].strip()
        nxt = image.next.get(pc)
        if observe is not None:
            observe(pc, depth, op, args)

        def edge(t, d=depth, s=stack):
            require(t in image.ins, f"unknown edge {pc:x} -> {t}")
            queue.append((t, d, s))

        if op == "push":
            require(re.fullmatch(r"(r[a-z0-9]+|0x8)", args), "unsupported push")
            edge(nxt, depth + 8)
        elif op == "pop":
            require(re.fullmatch(r"r[a-z0-9]+", args) and args != "rsp", "unsupported pop")
            edge(nxt, depth - 8)
        elif op in ("sub", "add") and args.startswith("rsp,"):
            require(re.fullmatch(r"rsp,0x[0-9a-f]+", args), "dynamic RSP")
            imm = int(args.split(",")[1], 16)
            edge(nxt, depth + (imm if op == "sub" else -imm))
        elif op == "and" and args == "rsp,0xfffffffffffffff0":
            edge(nxt, (depth+15) & ~15)
        elif op == "retfq":
            edge(image.indirect[pc][0], depth - 16)
        elif op == "ret":
            require(not args and stack, "unexpected return")
            target, before = stack[-1]
            require(depth == before + 8, "unbalanced return")
            edge(target, before, stack[:-1])
        elif op == "call":
            targets = image.indirect.get(pc)
            if targets is None:
                targets = (int(args.split()[0], 16),)
            require(len(targets) == 1 and depth % 16 == 0, "unresolved call or bad call alignment")
            t = targets[0]
            calls.add((pc, t))
            edge(t, depth + 8, stack + ((nxt, depth),))
        elif op == "jmp" or op in CONDITIONAL:
            targets = image.indirect.get(pc)
            if targets is None:
                targets = (int(args.split()[0], 16),)
            if not targets:
                faults.add(pc)
            for t in targets:
                edge(t)
            if op != "jmp":
                edge(nxt)
        elif op == "ud2":
            faults.add(pc)
        else:
            require(op in ORDINARY, f"unknown reachable op {pc:x} {op}")
            # Disallow any explicit write or exchange with stack pointer not
            # covered by rules above. The scan is not general alias analysis.
            require(not re.match(r"(rsp|esp|sp|spl)(?:,|$)", args)
                    and not (op == "xchg" and re.search(r"\b(rsp|esp|sp|spl)\b", args)),
                    f"unmodeled RSP change {pc:x} {op} {args}")
            require(not re.search(r"\[rsp\s*-", args), "negative literal RSP operand")
            edge(nxt)
    return peak, len(seen), len(reachable), len(calls), len(faults)


def self_test():
    def fixture(items, indirect=None):
        ins = {0x1000 + i: pair for i, pair in enumerate(items)}
        addresses = sorted(ins)
        return SimpleNamespace(ins=ins, next=dict(zip(addresses, addresses[1:])),
                               indirect=indirect or {})

    def reject(image, start=0x1000, depth=8, reason=None):
        try:
            walk(image, start, depth)
        except ValueError as exc:
            require(reason is None or str(exc) == reason, f"wrong rejection: {exc}")
            return
        raise ValueError("negative fixture accepted")

    # Balanced direct call and return plus a halt loop.
    valid = fixture([("push", "rax"), ("call", "1005"), ("pop", "rax"),
                     ("hlt", ""), ("jmp", "1003"), ("ret", "")])
    require(walk(valid, 0x1000, 8)[0][0] == 24, "balanced call depth")
    # Both branches; a conditional stack allocation cannot be ignored.
    branch = fixture([("je", "1003"), ("push", "rax"), ("jmp", "1003"),
                      ("hlt", ""), ("jmp", "1003")])
    require(walk(branch, 0x1000, 8)[0][0] == 16, "branch depth")
    reject(fixture([("mov", "rsp,rax")]))
    reject(fixture([("sub", "rsp,rax")]))
    reject(fixture([("jmp", "2000")]))
    reject(fixture([("call", "1000")]))  # entry RSP is not call-site aligned
    reject(fixture([("ret", "")]))       # no return context
    # The only difference from the admitted loop is the signed displacement.
    require(walk(fixture([("mov", "rax,QWORD PTR [rsp+0x8]"),
                          ("hlt", ""), ("jmp", "1001")]), 0x1000, 8)[0][0] == 8,
            "nonnegative RSP operand")
    reject(fixture([("mov", "rax,QWORD PTR [rsp-0x8]"),
                    ("hlt", ""), ("jmp", "1001")]), reason="negative literal RSP operand")
    reject(fixture([("push", "rax"), ("jmp", "1000")]))  # growth cycle
    reject(fixture([("iretq", "")]))
    # Keep each control loop-closed so rejection comes from the targeted rule.
    require(walk(fixture([("sub", "rsp,0x10"), ("add", "rsp,0x10"), ("hlt", ""), ("jmp", "1002")]), 0x1000, 8)[0][0] == 24, "add/sub depth")
    reject(fixture([("pop", "rsp"), ("hlt", ""), ("jmp", "1001")]))
    reject(fixture([("mov", "esp,eax"), ("hlt", ""), ("jmp", "1001")]))
    reject(fixture([("xchg", "rax,rsp"), ("hlt", ""), ("jmp", "1001")]))
    reject(fixture([("call", "1003"), ("hlt", ""), ("jmp", "1001"), ("push", "rax"), ("ret", "")]), depth=16)
    reject(fixture([("add", "rsp,0x10"), ("hlt", ""), ("jmp", "1001")]))
    reject(fixture([("call", "1003"), ("hlt", ""), ("jmp", "1001"), ("ret", "")]))
    print("RSP CFG controls: 4 positive, 14 rejected")

def main():
    if sys.argv[1:] == ["--self-test"]:
        self_test()
        return
    require(len(sys.argv) == 3 and sys.argv[1] in HASHES, "usage: m06_rsp_cfg.py PROFILE ELF")
    image = Image(sys.argv[1], Path(sys.argv[2]))
    whole = walk(image, image.entry, 8)
    post = walk(image, image.sym["embers_rust_kernel::run_kernel"], 8)
    stub = []
    for name in ("ud", "gp", "pf", "df"):
        results = [walk(image, image.sym[f"embers_{name}_stub"], residue) for residue in range(16)]
        stub.append(max(result[0][0]-residue for residue, result in enumerate(results)))
    print(f"{image.profile}: entry={whole[0][0]} at {whole[0][1]:x}; states={whole[1]}, PCs={whole[2]}, callsites={whole[3]}, fault sinks={whole[4]}; run_kernel={post[0][0]} at {post[0][1]:x}; post states={post[1]}, PCs={post[2]}, callsites={post[3]}; stub extra UD/GP/PF/DF={stub}")
    print("  peak returns:", ", ".join(f"{pc:x}@{depth}" for pc, depth in whole[0][2]))
    print("  indirect/far sites:", ", ".join(f"{pc:x}:{len(ts)}" for pc, ts in image.indirect.items()))


if __name__ == "__main__":
    main()
