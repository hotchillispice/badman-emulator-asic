#!/usr/bin/env python3
"""Badman Emulator assembler (spike 1).

ISA reference: docs/architecture.md.  Syntax summary:

    ; comment            (also //)
    .equ NAME, expr      define a constant (expr may use earlier constants and labels).
                         A value passed in `defines` / -D overrides the .equ (used for tuning).
    .word expr           emit a raw 16-bit word
    label:               labels may share a line with an instruction
    LDI   r1, 0x41       numbers: 123, 0x7B, 0b1111011, 'A'; expressions: BIT/2-3, (1<<4)|2
    ADDI  r1, -1         negative immediates are stored mod 256
    MOV   r1, r2         ALU: MOV ADD SUB AND OR XOR SHL SHR CMP NOT TST  (rd, rs)
    JMP   label          JZ JNZ JC JNC
    DJNZ  r1, label
    WAIT  521            1..4095 cycles (exact)
    WAITR r2, r3         {r2,r3} cycles (exact)
    WAITPIN 0, 1         pin, level
    PIN   3, 1           act: 0 | 1 | Z (release) | T (toggle)
    SHOUT r1, 2, MSB     options: MSB | LSB (default), OD
    SHIN  r1, 1, MSB     options: MSB | LSB (default)
    PORTW OUT, r1        ports: OUT BOUT BOE
    PORTR r1, UI         ports: UI UIO
    NOP / HALT

Python use:   from bmasm import assemble; words = assemble(src)
CLI:          bmasm.py prog.s [-o prog.hex] [--list]
"""

from __future__ import annotations

import argparse
import ast
import operator
import re
import sys

IMEM_WORDS = 128

ALU_FNS = {"MOV": 0, "ADD": 1, "SUB": 2, "AND": 3, "OR": 4, "XOR": 5,
           "SHL": 6, "SHR": 7, "CMP": 8, "NOT": 9, "TST": 10}
CONDS = {"JMP": 0, "JZ": 1, "JNZ": 2, "JC": 3, "JNC": 4}
PORTW_PORTS = {"OUT": 0, "BOUT": 1, "BOE": 2}
PORTR_PORTS = {"UI": 0, "UIO": 1}
PIN_ACTS = {"0": 0, "1": 1, "Z": 2, "T": 3, "LOW": 0, "HIGH": 1, "REL": 2, "TOGGLE": 3}

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.floordiv,  # "/" is integer division, as in most assemblers
           ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
           ast.LShift: operator.lshift, ast.RShift: operator.rshift,
           ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor}
_UNOPS = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert}


class AsmError(Exception):
    pass


def _eval(expr: str, syms: dict[str, int]) -> int:
    """Safely evaluate an integer constant expression."""
    expr = expr.strip()
    expr = re.sub(r"\b0b([01_]+)\b", lambda m: str(int(m.group(1).replace("_", ""), 2)), expr)

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, int):
                return node.value
            if isinstance(node.value, str) and len(node.value) == 1:
                return ord(node.value)
        if isinstance(node, ast.Name):
            if node.id in syms:
                return syms[node.id]
            raise AsmError(f"undefined symbol '{node.id}'")
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            return _BINOPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNOPS:
            return _UNOPS[type(node.op)](ev(node.operand))
        raise AsmError(f"bad expression '{expr}'")

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise AsmError(f"bad expression '{expr}'") from e
    return ev(tree)


def _split_ops(s: str) -> list[str]:
    s = s.strip()
    return [o.strip() for o in s.split(",")] if s else []


def _strip_comment(line: str) -> str:
    # don't cut inside a char literal like ';'
    out, q = [], False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "'":
            q = not q
        if not q and (ch == ";" or line.startswith("//", i)):
            break
        out.append(ch)
        i += 1
    return "".join(out).strip()


def assemble(src: str, defines: dict[str, int] | None = None) -> list[int]:
    """Assemble source text into a list of 16-bit words."""
    return assemble_with_listing(src, defines)[0]


def assemble_with_listing(src: str, defines: dict[str, int] | None = None):
    syms: dict[str, int] = dict(defines or {})
    predefined = set(syms)
    stmts = []  # (lineno, text, mnemonic, operands, addr)

    # pass 1: labels, .equ, addresses
    addr = 0
    for lineno, raw in enumerate(src.splitlines(), 1):
        line = _strip_comment(raw)
        while True:
            m = re.match(r"^([A-Za-z_.][\w.]*)\s*:(.*)$", line)
            if not m:
                break
            name = m.group(1)
            if name in syms:
                raise AsmError(f"line {lineno}: duplicate symbol '{name}'")
            syms[name] = addr
            line = m.group(2).strip()
        if not line:
            continue
        parts = line.split(None, 1)
        mnem = parts[0].upper()
        ops = _split_ops(parts[1]) if len(parts) > 1 else []
        if mnem == ".EQU":
            if len(ops) == 1 and " " in ops[0]:
                ops = ops[0].split(None, 1)
            if len(ops) != 2:
                raise AsmError(f"line {lineno}: .equ NAME, expr")
            try:
                if ops[0] not in predefined:
                    syms[ops[0]] = _eval(ops[1], syms)
            except AsmError as e:
                raise AsmError(f"line {lineno}: {e}") from None
            continue
        stmts.append((lineno, raw.rstrip(), mnem, ops, addr))
        addr += 1

    if addr > IMEM_WORDS:
        raise AsmError(f"program is {addr} words; imem holds {IMEM_WORDS}")

    words, listing = [], []
    for lineno, text, mnem, ops, a in stmts:
        try:
            w = _encode(mnem, ops, syms)
        except AsmError as e:
            raise AsmError(f"line {lineno}: {e}  ({text.strip()})") from None
        words.append(w)
        listing.append(f"{a:3d}  {w:04X}   {text}")
    return words, listing, syms


def _reg(s: str) -> int:
    m = re.fullmatch(r"[rR](\d+)", s.strip())
    if not m or not 0 <= int(m.group(1)) <= 15:
        raise AsmError(f"bad register '{s}'")
    return int(m.group(1))


def _encode(mnem: str, ops: list[str], syms: dict[str, int]) -> int:
    def n_ops(*allowed):
        if len(ops) not in allowed:
            raise AsmError(f"{mnem} takes {' or '.join(map(str, allowed))} operand(s)")

    def val(s, lo, hi, what="value"):
        v = _eval(s, syms)
        if not lo <= v <= hi:
            raise AsmError(f"{what} {v} out of range {lo}..{hi}")
        return v

    def imm8(s):
        return val(s, -128, 255, "immediate") & 0xFF

    def pin(s):
        return val(s, 0, 15, "pin")

    def addr(s):
        return val(s, 0, IMEM_WORDS - 1, "address")

    def flags(rest, allowed):
        got = {o.upper() for o in rest}
        bad = got - set(allowed)
        if bad:
            raise AsmError(f"unknown option(s) {sorted(bad)}")
        if "MSB" in got and "LSB" in got:
            raise AsmError("MSB and LSB are exclusive")
        return got

    if mnem == "NOP":
        n_ops(0)
        return 0x0000
    if mnem == "HALT":
        n_ops(0)
        return 0x0100
    if mnem == ".WORD":
        n_ops(1)
        return val(ops[0], 0, 0xFFFF, "word")
    if mnem in ("LDI", "ADDI", "CMPI"):
        n_ops(2)
        op = {"LDI": 1, "ADDI": 2, "CMPI": 3}[mnem]
        return (op << 12) | (_reg(ops[0]) << 8) | imm8(ops[1])
    if mnem in ALU_FNS:
        n_ops(1, 2)
        rd = _reg(ops[0])
        rs = _reg(ops[1]) if len(ops) == 2 else rd
        return (4 << 12) | (rd << 8) | (rs << 4) | ALU_FNS[mnem]
    if mnem in CONDS:
        n_ops(1)
        return (5 << 12) | (CONDS[mnem] << 8) | addr(ops[0])
    if mnem == "DJNZ":
        n_ops(2)
        return (6 << 12) | (_reg(ops[0]) << 8) | addr(ops[1])
    if mnem == "WAIT":
        n_ops(1)
        return (7 << 12) | val(ops[0], 1, 4095, "wait count")
    if mnem == "WAITR":
        n_ops(2)
        return (8 << 12) | (_reg(ops[0]) << 8) | (_reg(ops[1]) << 4)
    if mnem == "WAITPIN":
        n_ops(2)
        return (9 << 12) | (val(ops[1], 0, 1, "level") << 8) | pin(ops[0])
    if mnem == "PIN":
        n_ops(2)
        a = ops[1].strip().upper()
        if a not in PIN_ACTS:
            a = str(_eval(ops[1], syms))
            if a not in ("0", "1"):
                raise AsmError(f"bad pin action '{ops[1]}' (0, 1, Z, T)")
        return (0xA << 12) | (PIN_ACTS[a] << 4) | pin(ops[0])
    if mnem == "SHOUT":
        n_ops(2, 3, 4)
        f = flags(ops[2:], ("MSB", "LSB", "OD"))
        return ((0xB << 12) | (_reg(ops[0]) << 8) | (("MSB" in f) << 7) | (("OD" in f) << 6)
                | pin(ops[1]))
    if mnem == "SHIN":
        n_ops(2, 3)
        f = flags(ops[2:], ("MSB", "LSB"))
        return (0xC << 12) | (_reg(ops[0]) << 8) | (("MSB" in f) << 7) | pin(ops[1])
    if mnem == "PORTW":
        n_ops(2)
        p = ops[0].upper()
        port = PORTW_PORTS[p] if p in PORTW_PORTS else val(ops[0], 0, 2, "port")
        return (0xD << 12) | (port << 8) | (_reg(ops[1]) << 4)
    if mnem == "PORTR":
        n_ops(2)
        p = ops[1].upper()
        port = PORTR_PORTS[p] if p in PORTR_PORTS else val(ops[1], 0, 1, "port")
        return (0xE << 12) | (_reg(ops[0]) << 8) | (port << 4)
    raise AsmError(f"unknown mnemonic '{mnem}'")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Badman Emulator assembler")
    ap.add_argument("src")
    ap.add_argument("-o", "--output", help="hex output (one 4-digit word per line)")
    ap.add_argument("-D", action="append", default=[], metavar="NAME=VAL",
                    help="predefine a constant")
    ap.add_argument("--list", action="store_true", help="print a listing")
    a = ap.parse_args(argv)
    defines = {}
    for d in a.D:
        k, _, v = d.partition("=")
        defines[k] = _eval(v, {})
    with open(a.src) as f:
        src = f.read()
    try:
        words, listing, _ = assemble_with_listing(src, defines)
    except AsmError as e:
        print(f"{a.src}: {e}", file=sys.stderr)
        return 1
    if a.list:
        print("\n".join(listing))
    if a.output:
        with open(a.output, "w") as f:
            f.write("".join(f"{w:04X}\n" for w in words))
    print(f"{a.src}: {len(words)}/{IMEM_WORDS} words", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
