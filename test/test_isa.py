# SPDX-License-Identifier: Apache-2.0
"""One or more tests per instruction of the Badman Emulator ISA (docs/architecture.md).

The expected values come from a small Python reference model written from the ISA document,
not from the RTL.
"""

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from badman import Recorder, edges, setup

# ------------------------------------------------------------------ helpers


def with_flags(body: str) -> str:
    """Wrap `body` so that afterwards r14 = C flag and r15 = Z flag."""
    return f"""
        LDI r14, 0
        LDI r15, 0
{body}
        JNC fl_nc
        LDI r14, 1
fl_nc:  JNZ fl_nz
        LDI r15, 1
fl_nz:  HALT
"""


def set_c(cin: int) -> str:
    """Body snippet that sets C = cin (Z gets clobbered; every flag-setting op rewrites Z)."""
    return f"        LDI r13, {cin}\n        CMPI r13, 1\n"


async def run_rec(bm, prog: str, regs=None):
    """Run a program to HALT while recording the pins every cycle."""
    rec = Recorder(bm.dut)
    await bm.load(prog, regs)
    rec.start()
    await bm.run()
    await bm.wait_halt()
    rec.stop()
    return rec


def pulse_width(trace):
    """Cycles between the first rising and the following falling edge."""
    e = edges(trace)
    assert len(e) >= 2 and e[0][1] == 1 and e[1][1] == 0, f"no clean pulse: {e}"
    return e[1][0] - e[0][0]


# ------------------------------------------------------------------ reference model


def alu_model(fn: str, a: int, b: int, cin: int):
    """Returns (new rd or None if not written, Z, C) per docs/architecture.md."""
    c = cin
    if fn == "MOV":
        r = b
    elif fn == "ADD":
        s = a + b
        r, c = s & 0xFF, int(s > 0xFF)
    elif fn == "SUB":
        r, c = (a - b) & 0xFF, int(a >= b)
    elif fn == "AND":
        r = a & b
    elif fn == "OR":
        r = a | b
    elif fn == "XOR":
        r = a ^ b
    elif fn == "SHL":
        r, c = (b << 1) & 0xFF, b >> 7
    elif fn == "SHR":
        r, c = b >> 1, b & 1
    elif fn == "CMP":
        return None, int(a == b), int(a >= b)
    elif fn == "NOT":
        r = ~b & 0xFF
    elif fn == "TST":
        return None, int((a & b) == 0), c
    else:
        raise ValueError(fn)
    return r, int(r == 0), c


# ------------------------------------------------------------------ data instructions


@cocotb.test()
async def test_ldi(dut):
    bm = await setup(dut)
    vals = {r: (r * 17 + 3) & 0xFF for r in range(16)}
    prog = "".join(f"LDI r{r}, {v}\n" for r, v in vals.items()) + "HALT\n"
    assert await bm.run_prog(prog) == vals


@cocotb.test()
async def test_addi(dut):
    bm = await setup(dut)
    for a, imm, exp, z, c in [(250, 10, 4, 0, 1), (255, 1, 0, 1, 1), (5, -1, 4, 0, 1),
                              (0, 0, 0, 1, 0), (1, 2, 3, 0, 0), (0x7F, 1, 0x80, 0, 0)]:
        r = await bm.run_prog(with_flags(f"LDI r1, {a}\nADDI r1, {imm}\n"))
        assert (r[1], r[15], r[14]) == (exp, z, c), f"ADDI {a},{imm}: {r[1]} Z{r[15]} C{r[14]}"


@cocotb.test()
async def test_cmpi(dut):
    bm = await setup(dut)
    for a, imm in [(5, 5), (4, 5), (6, 5), (0, 255), (255, 0), (0, 0)]:
        r = await bm.run_prog(with_flags(f"LDI r1, {a}\nCMPI r1, {imm}\n"))
        assert r[1] == a, "CMPI must not write rd"
        assert (r[15], r[14]) == (int(a == imm), int(a >= imm)), f"CMPI {a},{imm}"


@cocotb.test()
async def test_alu(dut):
    """Every ALU function, against the reference model, incl. flags and C-preservation."""
    bm = await setup(dut)
    rng = random.Random(1234)
    vectors = [(0, 0), (255, 1), (1, 255), (0x80, 0x80), (5, 3), (3, 5), (0xAA, 0x55), (0xFF, 0xFF)]
    vectors += [(rng.randrange(256), rng.randrange(256)) for _ in range(3)]
    for fn in ["MOV", "ADD", "SUB", "AND", "OR", "XOR", "SHL", "SHR", "CMP", "NOT", "TST"]:
        for i, (a, b) in enumerate(vectors):
            cin = i & 1
            prog = with_flags(set_c(cin) + f"LDI r1, {a}\nLDI r2, {b}\n{fn} r1, r2\n")
            await bm.load(prog)
            await bm.run()
            await bm.wait_halt()
            r = {k: await bm.read_reg(k) for k in (1, 2, 14, 15)}
            res, z, c = alu_model(fn, a, b, cin)
            exp_r1 = a if res is None else res
            got = (r[1], r[15], r[14])
            assert got == (exp_r1, z, c), f"{fn} a={a:#x} b={b:#x} cin={cin}: got {got}, exp {(exp_r1, z, c)}"
            assert r[2] == b, f"{fn} clobbered rs"


@cocotb.test()
async def test_alu_reserved_fn_is_nop(dut):
    bm = await setup(dut)
    # ALU fn 15 (reserved) on r1, r2: must not write r1
    r = await bm.run_prog("LDI r1, 0x11\nLDI r2, 0x22\n.word 0x412F\nHALT\n")
    assert r[1] == 0x11


# ------------------------------------------------------------------ control flow


@cocotb.test()
async def test_jcc(dut):
    bm = await setup(dut)
    flag_setup = {  # (Z, C) -> snippet
        (1, 1): "LDI r1, 0\nCMPI r1, 0\n",
        (0, 0): "LDI r1, 1\nCMPI r1, 2\n",
        (0, 1): "LDI r1, 1\nCMPI r1, 0\n",
        (1, 0): "LDI r1, 0\nADDI r1, 0\n",
    }
    conds = {"JMP": lambda z, c: 1, "JZ": lambda z, c: z, "JNZ": lambda z, c: 1 - z,
             "JC": lambda z, c: c, "JNC": lambda z, c: 1 - c}
    for (z, c), snip in flag_setup.items():
        for cc, f in conds.items():
            prog = f"{snip}{cc} taken\nLDI r5, 1\nHALT\ntaken: LDI r5, 2\nHALT\n"
            r = await bm.run_prog(prog)
            assert r[5] == (2 if f(z, c) else 1), f"{cc} with Z={z} C={c}"
        # undefined condition code 7 never jumps
        prog = f"{snip}.word 0x5706\nLDI r5, 1\nHALT\nNOP\nNOP\nNOP\nLDI r5, 2\nHALT\n"
        assert (await bm.run_prog(prog))[5] == 1


@cocotb.test()
async def test_djnz(dut):
    bm = await setup(dut)
    for n, iters in [(5, 5), (1, 1), (0, 256)]:
        prog = f"LDI r1, {n}\nLDI r2, 0\nloop: ADDI r2, 1\nDJNZ r1, loop\nHALT\n"
        r = await bm.run_prog(prog, max_polls=400)
        assert r[1] == 0 and r[2] == iters % 256, f"DJNZ from {n}: r1={r[1]} r2={r[2]}"


@cocotb.test()
async def test_djnz_preserves_flags(dut):
    bm = await setup(dut)
    r = await bm.run_prog(with_flags(set_c(1) + "LDI r1, 2\nl: DJNZ r1, l\n"))
    assert (r[14], r[15]) == (1, 1), "DJNZ must not touch flags (C=1,Z=1 from CMPI 1,1)"


@cocotb.test()
async def test_timing_branch_and_loop(dut):
    """Taken jumps and DJNZ iterations take exactly 1 cycle each."""
    bm = await setup(dut)
    rec = await run_rec(bm, "PIN 0, 1\nJMP l\nNOP\nl: PIN 0, 0\nHALT\n")
    assert pulse_width(rec.uo_bit(0)) == 2  # JMP + PIN
    for n in (1, 3, 10):
        rec = await run_rec(bm, f"PIN 0, 1\nLDI r1, {n}\nl: DJNZ r1, l\nPIN 0, 0\nHALT\n")
        assert pulse_width(rec.uo_bit(0)) == n + 2, f"DJNZ loop of {n}"


@cocotb.test()
async def test_nop_halt_reserved(dut):
    bm = await setup(dut)
    await bm.load("NOP\nNOP\n.word 0xF123\nLDI r1, 7\nHALT\nLDI r1, 9\nHALT\n")
    await bm.run()
    assert await bm.wait_halt() == 4
    assert await bm.read_reg(1) == 7


# ------------------------------------------------------------------ waits


@cocotb.test()
async def test_wait_exact(dut):
    bm = await setup(dut)
    for n in (1, 2, 3, 10, 100):
        rec = await run_rec(bm, f"PIN 0, 1\nWAIT {n}\nPIN 0, 0\nHALT\n")
        assert pulse_width(rec.uo_bit(0)) == n + 1, f"WAIT {n}"


@cocotb.test()
async def test_wait_max(dut):
    bm = await setup(dut)
    rec = await run_rec(bm, "PIN 0, 1\nWAIT 4095\nPIN 0, 0\nHALT\n")
    assert pulse_width(rec.uo_bit(0)) == 4096


@cocotb.test()
async def test_waitr_exact(dut):
    bm = await setup(dut)
    for v in (0, 1, 2, 7, 300):
        prog = f"LDI r1, {v >> 8}\nLDI r2, {v & 0xFF}\nPIN 0, 1\nWAITR r1, r2\nPIN 0, 0\nHALT\n"
        rec = await run_rec(bm, prog)
        assert pulse_width(rec.uo_bit(0)) == max(v, 1) + 1, f"WAITR {v}"


@cocotb.test()
async def test_waitpin(dut):
    """WAITPIN stalls until the pin matches; input-to-output latency is fixed."""
    bm = await setup(dut)
    for pin in (0, 4, 8, 15):
        prog = f"WAITPIN {pin}, 1\nPIN 1, 1\nWAITPIN {pin}, 0\nPIN 1, 0\nHALT\n"
        await bm.load(prog)
        await bm.run()
        await ClockCycles(dut.clk, 100)
        assert (bm.uo() >> 1) & 1 == 0, "WAITPIN did not stall"
        lat = []
        for lvl in (1, 0):
            await FallingEdge(dut.clk)
            if pin < 8:
                bm.set_ui(pin, lvl)
            else:
                dut.uio_in.value = lvl << (pin - 8)
            n = 0
            while (bm.uo() >> 1) & 1 != lvl:
                await FallingEdge(dut.clk)
                n += 1
                assert n < 20
            lat.append(n)
        assert lat == [4, 4], f"pin {pin}: latency {lat} (expected 2 sync + 1 WAITPIN + 1 PIN)"
        await bm.wait_halt()


# ------------------------------------------------------------------ pins


@cocotb.test()
async def test_pin_actions(dut):
    bm = await setup(dut)
    prog = """
        PIN 0, 1
        PIN 2, 1
        PIN 6, 1
        PIN 7, 1        ; host MISO pin: ignored
        PIN 2, T        ; -> 0
        PIN 3, T        ; -> 1
        PIN 4, Z        ; no effect on output-only pins
        PIN 8, 1        ; uio0 drive 1
        PIN 9, 0        ; uio1 drive 0
        PIN 10, T       ; uio2 toggle -> drive 1
        PIN 11, 1
        PIN 11, Z       ; uio3 released (out value kept)
        HALT
    """
    await bm.run_prog(prog)
    assert bm.uo() == 0b0100_1001, f"uo_out={bm.uo():#x}"
    assert int(dut.uio_out.value) == 0b0000_1101
    assert int(dut.uio_oe.value) == 0b0000_0111


@cocotb.test()
async def test_pin_timing(dut):
    """Back-to-back PIN instructions change the pin every cycle."""
    bm = await setup(dut)
    rec = await run_rec(bm, "PIN 0, 1\nPIN 0, 0\nPIN 0, 1\nPIN 0, T\nHALT\n")
    e = edges(rec.uo_bit(0))
    assert [v for _, v in e] == [1, 0, 1, 0]
    assert [b[0] - a[0] for a, b in zip(e, e[1:])] == [1, 1, 1]


def marker(rec):
    """Sample index where the marker pin uo[1] rises (programs clear it first)."""
    return next(i for i, v in edges(rec.uo_bit(1)) if v == 1)


async def _shout_bits(bm, prog, sample):
    """Run a program that marks with PIN 1,1 right before the first SHOUT; return 8 samples."""
    rec = await run_rec(bm, prog)
    start = marker(rec)
    return [sample(rec, start + 1 + k) for k in range(8)]


@cocotb.test()
async def test_shout(dut):
    bm = await setup(dut)
    val = 0xA5
    for order, exp in (("LSB", [(val >> k) & 1 for k in range(8)]),
                       ("MSB", [(val >> (7 - k)) & 1 for k in range(8)])):
        prog = f"PIN 1, 0\nLDI r1, {val}\nPIN 1, 1\n" + f"SHOUT r1, 0, {order}\n" * 8 + "HALT\n"
        got = await _shout_bits(bm, prog, lambda rec, i: rec.uo_bit(0)[i])
        assert got == exp, f"SHOUT {order}: {got}"
        assert await bm.read_reg(1) == 0
    # partial shift leaves the remaining bits
    r = await bm.run_prog(f"LDI r1, {val}\n" + "SHOUT r1, 0\n" * 3 + "HALT\n")
    assert r[1] == val >> 3
    r = await bm.run_prog(f"LDI r1, {val}\n" + "SHOUT r1, 0, MSB\n" * 3 + "HALT\n")
    assert r[1] == (val << 3) & 0xFF


@cocotb.test()
async def test_shout_open_drain(dut):
    """SHOUT ... OD on a uio pin: 1 = released (oe=0), 0 = driven low."""
    bm = await setup(dut)
    val = 0x96
    prog = f"PIN 1, 0\nLDI r1, {val}\nPIN 1, 1\n" + "SHOUT r1, 9, MSB, OD\n" * 8 + "HALT\n"
    rec = await run_rec(bm, prog)
    start = marker(rec)
    oe = [rec.oe_bit(1)[start + 1 + k] for k in range(8)]
    out = [rec.uio_bit(1)[start + 1 + k] for k in range(8)]
    assert oe == [1 - ((val >> (7 - k)) & 1) for k in range(8)], oe
    assert out == [0] * 8
    # without OD a uio pin is push-pull
    prog = f"PIN 1, 0\nLDI r1, {val}\nPIN 1, 1\n" + "SHOUT r1, 9, MSB\n" * 8 + "HALT\n"
    rec = await run_rec(bm, prog)
    start = marker(rec)
    assert [rec.uio_bit(1)[start + 1 + k] for k in range(8)] == [(val >> (7 - k)) & 1 for k in range(8)]
    assert all(rec.oe_bit(1)[start + 1 + k] for k in range(8))


@cocotb.test()
async def test_shin(dut):
    bm = await setup(dut)
    for pin in (1, 8):
        for lvl in (0, 1):
            if pin < 8:
                bm.set_ui(pin, lvl)
            else:
                dut.uio_in.value = lvl << (pin - 8)
            await ClockCycles(dut.clk, 3)
            r = await bm.run_prog(f"LDI r1, 0x81\nLDI r2, 0x81\nSHIN r1, {pin}, MSB\n"
                                  f"SHIN r2, {pin}, LSB\nHALT\n")
            assert r[1] == ((0x81 << 1) & 0xFF) | lvl, f"SHIN MSB pin {pin}={lvl}: {r[1]:#x}"
            assert r[2] == (0x81 >> 1) | (lvl << 7), f"SHIN LSB pin {pin}={lvl}: {r[2]:#x}"
    dut.uio_in.value = 0
    bm.set_ui(1, 0)


@cocotb.test()
async def test_portw(dut):
    bm = await setup(dut)
    await bm.run_prog("LDI r1, 0xFF\nPORTW OUT, r1\nLDI r2, 0x5A\nPORTW BOUT, r2\n"
                      "LDI r3, 0xC3\nPORTW BOE, r3\nHALT\n")
    assert bm.uo() == 0x7F, "OUT drives uo[6:0]; uo[7] stays MISO"
    assert int(dut.uio_out.value) == 0x5A
    assert int(dut.uio_oe.value) == 0xC3


@cocotb.test()
async def test_portr(dut):
    bm = await setup(dut)
    for lo, uio in ((0x1A, 0x3C), (0x05, 0xF0)):
        for b in range(5):
            bm.set_ui(b, (lo >> b) & 1)
        dut.uio_in.value = uio
        await ClockCycles(dut.clk, 3)
        # The host pins (ui[7:5]) are live inputs too: the run command lands while CS_N is
        # still low, and status polling drives them again. So WAIT until the run transaction
        # is over, and don't poll until the PORTRs have executed (CS_N idle high, SCK/MOSI low).
        await bm.load("WAIT 50\nPORTR r1, UI\nPORTR r2, UIO\nHALT\n")
        await bm.run()
        await ClockCycles(dut.clk, 100)
        await bm.wait_halt()
        r = await bm.read_regs((1, 2))
        assert r[1] == 0x80 | lo, f"PORTR UI {r[1]:#x}"
        assert r[2] == uio
