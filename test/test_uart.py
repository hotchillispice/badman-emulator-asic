# SPDX-License-Identifier: Apache-2.0
"""UART TX / RX example programs (examples/uart_*.s) against the 8N1 model in proto_models.py."""

import os

import cocotb
from cocotb.triggers import ClockCycles

from badman import CLK_NS, Recorder, assemble, setup
from proto_models import uart_decode, uart_drive

EX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples")
CLK_HZ = 1_000_000_000 // CLK_NS


def prog(name, **defines):
    with open(os.path.join(EX, name)) as f:
        return assemble(f.read(), defines)


def bit_cycles(baud):
    return round(CLK_HZ / baud)


async def wait_reg(bm, reg, val, polls=500, gap=20):
    for _ in range(polls):
        if await bm.read_reg(reg) == val:
            return
        await ClockCycles(bm.dut.clk, gap)
    raise AssertionError(f"r{reg} never became {val}")


async def uart_tx_run(dut, baud, data):
    bm = await setup(dut)
    bit = bit_cycles(baud)
    rec = Recorder(dut)
    await bm.load(prog("uart_tx.s"), regs={10: (bit - 2) >> 8, 11: (bit - 2) & 0xFF})
    rec.start()
    await bm.run()
    for b in data:
        await wait_reg(bm, 0, 0)
        await bm.write_reg(1, b)
        await bm.write_reg(0, 1)
    await wait_reg(bm, 0, 0)
    await ClockCycles(dut.clk, 11 * bit)
    rec.stop()
    return rec, bit


@cocotb.test()
async def test_uart_tx_115200(dut):
    data = [ord(c) for c in "Hi!\n"] + [0x00, 0xFF, 0x55, 0xAA, 0x80, 0x01]
    rec, bit = await uart_tx_run(dut, 115200, data)
    tx = rec.uo_bit(0)
    frames = uart_decode(tx, bit, tol=0)
    assert [f.data for f in frames] == data, [hex(f.data) for f in frames]
    for f in frames:
        assert f.framing_ok, f
        assert not f.timing_errors, f"edges off the {bit}-cycle bit grid: {f.timing_errors}"
    # stop bit + idle between frames is at least one bit
    for a, b in zip(frames, frames[1:]):
        assert b.start - a.start >= 10 * bit
    # line idles high before the first frame and after the last
    assert tx[frames[0].start - 1] == 1 and tx[-1] == 1


@cocotb.test()
async def test_uart_tx_1mbaud(dut):
    """Same program, a different baud set purely by the host (50 cycles/bit)."""
    data = [0x3C, 0xC3, 0x00, 0xFF]
    rec, bit = await uart_tx_run(dut, 1_000_000, data)
    frames = uart_decode(rec.uo_bit(0), bit, tol=0)
    assert [f.data for f in frames] == data
    assert all(f.framing_ok and not f.timing_errors for f in frames)


async def uart_rx_setup(dut, bit):
    bm = await setup(dut)
    bm.set_ui(0, 1)  # RX idles high
    await bm.load(prog("uart_rx.s"), regs={10: (bit - 2) >> 8, 11: (bit - 2) & 0xFF,
                                           12: (bit // 2 - 3) >> 8, 13: (bit // 2 - 3) & 0xFF})
    await bm.run()
    return bm


@cocotb.test()
async def test_uart_rx(dut):
    """Receive bytes at 115200 and at +-3 % baud error (a receiver must tolerate a few %)."""
    bit = bit_cycles(115200)
    bm = await uart_rx_setup(dut, bit)
    setter = lambda v: bm.set_ui(0, v)  # noqa: E731
    for actual_bit in (bit, bit * 1.03, bit * 0.97):
        for b in (0x55, 0x00, 0xFF, 0xA7, ord("Z")):
            await uart_drive(setter, dut.clk, [b], actual_bit)
            await wait_reg(bm, 0, 1)
            got = await bm.read_reg(1)
            assert got == b, f"bit={actual_bit:.1f}: sent {b:#x} got {got:#x}"
            await bm.write_reg(0, 0)
    assert await bm.read_reg(4) == 0, "unexpected framing errors"
    assert await bm.read_reg(5) == 0, "unexpected overruns"


@cocotb.test()
async def test_uart_rx_back_to_back_and_errors(dut):
    bit = bit_cycles(1_000_000)
    bm = await uart_rx_setup(dut, bit)
    setter = lambda v: bm.set_ui(0, v)  # noqa: E731
    # two frames back to back (1 stop bit, no gap) without the host collecting: overrun
    await uart_drive(setter, dut.clk, [0x11, 0x22], bit)
    await wait_reg(bm, 0, 1)
    await ClockCycles(dut.clk, 2 * bit)
    assert await bm.read_reg(1) == 0x22
    assert await bm.read_reg(5) == 1, "overrun not counted"
    await bm.write_reg(0, 0)
    # framing error: stop bit = 0 -> byte dropped, r4 counts
    await uart_drive(setter, dut.clk, [0x33], bit, stop_bits=[0])
    await ClockCycles(dut.clk, 3 * bit)
    assert await bm.read_reg(4) == 1
    assert await bm.read_reg(0) == 0
    # and the receiver recovers
    await uart_drive(setter, dut.clk, [0x44], bit, gap=2 * bit)
    await wait_reg(bm, 0, 1)
    assert await bm.read_reg(1) == 0x44


@cocotb.test()
async def test_uart_rx_glitch_rejected(dut):
    """A low pulse shorter than half a bit is not a start bit."""
    bit = bit_cycles(1_000_000)
    bm = await uart_rx_setup(dut, bit)
    bm.set_ui(0, 0)
    await ClockCycles(dut.clk, bit // 4)
    bm.set_ui(0, 1)
    await ClockCycles(dut.clk, 12 * bit)
    assert await bm.read_reg(0) == 0, "glitch was received as a byte"
    assert await bm.read_reg(4) == 0
    await uart_drive(lambda v: bm.set_ui(0, v), dut.clk, [0x5E], bit)
    await wait_reg(bm, 0, 1)
    assert await bm.read_reg(1) == 0x5E
