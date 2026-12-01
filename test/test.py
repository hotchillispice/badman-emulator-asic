# SPDX-License-Identifier: Apache-2.0
"""Host interface, reset and control tests for the Badman Emulator."""

import cocotb
from cocotb.triggers import ClockCycles

from badman import setup


@cocotb.test()
async def test_reset_state(dut):
    """After rst_n every output is a known 0, the core is halted, PC=0, all regs are 0."""
    bm = await setup(dut)
    for sig in (dut.uo_out, dut.uio_out, dut.uio_oe):
        assert sig.value.is_resolvable, f"{sig._name} has X/Z after reset: {sig.value}"
        assert int(sig.value) == 0, f"{sig._name} = {sig.value} after reset"
    assert await bm.status() == (False, 0)
    regs = await bm.read_regs()
    assert all(v == 0 for v in regs.values()), regs


@cocotb.test()
async def test_reg_roundtrip(dut):
    """Host can write and read back every register."""
    bm = await setup(dut)
    vals = {r: (0x5A ^ (r * 37)) & 0xFF for r in range(16)}
    for r, v in vals.items():
        await bm.write_reg(r, v)
    assert await bm.read_regs() == vals


@cocotb.test()
async def test_reg_roundtrip_slow_sck(dut):
    """Host SPI also works at a slower SCK (clk/22)."""
    bm = await setup(dut, sck_div=22)
    for r, v in ((0, 0x00), (7, 0xFF), (15, 0xA5)):
        await bm.write_reg(r, v)
        assert await bm.read_reg(r) == v


@cocotb.test()
async def test_load_run_status(dut):
    """Load a program, run it, and see the core halt with PC at the HALT instruction."""
    bm = await setup(dut)
    await bm.load("LDI r1, 0x42\nNOP\nNOP\nHALT\nLDI r1, 0x99\n")
    assert await bm.status() == (False, 0)
    await bm.run()
    pc = await bm.wait_halt()
    assert pc == 3
    assert await bm.read_reg(1) == 0x42


@cocotb.test()
async def test_halt_and_resume(dut):
    """The host can halt a running program and resume it without reset."""
    bm = await setup(dut)
    await bm.load("loop: ADDI r1, 1\nWAIT 20\nJMP loop\n")
    await bm.run()
    await ClockCycles(dut.clk, 500)
    await bm.ctl(run=False)
    a = await bm.read_reg(1)
    await ClockCycles(dut.clk, 500)
    b = await bm.read_reg(1)
    assert a == b and a > 0, (a, b)
    running, _ = await bm.status()
    assert not running
    await bm.ctl(run=True)  # resume, no reset
    await ClockCycles(dut.clk, 500)
    c = await bm.read_reg(1)
    assert c > b, (b, c)


@cocotb.test()
async def test_rst_n_clears_everything(dut):
    """rst_n mid-run clears pins, regs, PC, run state and program memory."""
    bm = await setup(dut)
    await bm.load("PIN 0, 1\nPIN 8, 1\nLDI r3, 7\nloop: JMP loop\n")
    await bm.run()
    await ClockCycles(dut.clk, 50)
    assert bm.uo() & 1 and int(dut.uio_oe.value) & 1
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)
    assert int(dut.uo_out.value) == 0 and int(dut.uio_out.value) == 0
    assert int(dut.uio_oe.value) == 0
    assert await bm.status() == (False, 0)
    assert await bm.read_reg(3) == 0
    # imem was cleared to NOPs: running now never reaches a HALT and never writes r3
    await bm.run()
    await ClockCycles(dut.clk, 300)
    running, _ = await bm.status()
    assert running
    assert await bm.read_reg(3) == 0
