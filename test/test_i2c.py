# SPDX-License-Identifier: Apache-2.0
"""I2C master example program (examples/i2c_master.s) against the open-drain bus + slave model."""

import cocotb

from badman import CLK_NS, setup
from proto_models import I2cBus
from test_uart import prog, wait_reg

START, STOP, WRITE, READ = 1, 2, 3, 4
ADDR = 0x50


async def cmd(bm, c, r1=None):
    if r1 is not None:
        await bm.write_reg(1, r1)
    await bm.write_reg(0, c)
    await wait_reg(bm, 0, 0, polls=2000)
    return await bm.read_reg(2)


async def i2c_setup(dut, **bus_kw):
    bm = await setup(dut)
    bus = I2cBus(dut, CLK_NS, **bus_kw).start()
    await bm.load(prog("i2c_master.s"))
    await bm.run()
    return bm, bus


async def write_then_read(bm):
    # write two bytes at pointer 0x10
    await cmd(bm, START)
    acks = [await cmd(bm, WRITE, b) for b in (ADDR << 1, 0x10, 0xDE, 0xAD)]
    await cmd(bm, STOP)
    # set pointer, repeated START, read two bytes (ACK then NACK)
    await cmd(bm, START)
    acks += [await cmd(bm, WRITE, b) for b in (ADDR << 1, 0x10)]
    await cmd(bm, START)
    acks.append(await cmd(bm, WRITE, (ADDR << 1) | 1))
    d0 = await cmd(bm, READ, 0)
    d1 = await cmd(bm, READ, 1)
    await cmd(bm, STOP)
    return acks, [d0, d1]


EXPECTED_EVENTS = [
    ("START",), ("ADDR", ADDR, "W", 0), ("WR", 0x10, 0), ("WR", 0xDE, 0), ("WR", 0xAD, 0), ("STOP",),
    ("START",), ("ADDR", ADDR, "W", 0), ("WR", 0x10, 0),
    ("START",), ("ADDR", ADDR, "R", 0), ("RD", 0xDE, 0), ("RD", 0xAD, 1), ("STOP",),
]


@cocotb.test()
async def test_i2c_write_read(dut):
    bm, bus = await i2c_setup(dut)
    acks, data = await write_then_read(bm)
    bus.stop()
    assert bus.errors == [], "\n".join(bus.errors)
    assert bus.events == EXPECTED_EVENTS, bus.events
    assert acks == [0] * 7
    assert data == [0xDE, 0xAD]
    assert bus.mem[0x10:0x12] == [0xDE, 0xAD]


@cocotb.test()
async def test_i2c_nack(dut):
    """Nobody at address 0x51: the master sees NACK and can still STOP cleanly."""
    bm, bus = await i2c_setup(dut)
    await cmd(bm, START)
    ack = await cmd(bm, WRITE, 0x51 << 1)
    await cmd(bm, STOP)
    bus.stop()
    assert ack == 1
    assert bus.errors == [], bus.errors
    assert bus.events == [("START",), ("ADDR", 0x51, "W", 1), ("STOP",)]


@cocotb.test()
async def test_i2c_clock_stretching(dut):
    """The slave holds SCL low for 300 cycles after each ack; the master must wait it out."""
    bm, bus = await i2c_setup(dut, stretch_cycles=300)
    acks, data = await write_then_read(bm)
    bus.stop()
    assert bus.errors == [], "\n".join(bus.errors)
    assert bus.events == EXPECTED_EVENTS, bus.events
    assert data == [0xDE, 0xAD] and acks == [0] * 7


@cocotb.test()
async def test_i2c_checker_catches_too_fast_clock(dut):
    """Negative test of the checker itself: Q=10 (~1 MHz SCL) must violate Fast-mode limits."""
    bm = await setup(dut)
    bus = I2cBus(dut, CLK_NS).start()
    await bm.load(prog("i2c_master.s", Q=10))
    await bm.run()
    await cmd(bm, START)
    await cmd(bm, WRITE, ADDR << 1)
    await cmd(bm, STOP)
    bus.stop()
    text = "\n".join(bus.errors)
    for name in ("tLOW", "tHIGH", "SCL period"):
        assert name in text, f"checker missed {name}:\n{text}"
    # protocol is still decoded correctly at the faster rate
    assert bus.events == [("START",), ("ADDR", ADDR, "W", 0), ("STOP",)]
