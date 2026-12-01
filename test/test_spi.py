# SPDX-License-Identifier: Apache-2.0
"""SPI master example program (examples/spi_master.s) against the mode-0 slave model."""

import cocotb

from badman import setup
from proto_models import SpiSlaveMode0
from test_uart import prog, wait_reg

SCK, MOSI, CS, MISO = 1, 2, 3, 1


async def spi_xfer(bm, data):
    """Send `data` as one transaction via the mailbox; return the bytes received."""
    got = []
    for i, b in enumerate(data):
        await bm.write_reg(1, b)
        await bm.write_reg(0, 2 if i == len(data) - 1 else 1)
        await wait_reg(bm, 0, 0)
        got.append(await bm.read_reg(2))
    return got


async def run_spi(dut, half):
    bm = await setup(dut)
    slave = SpiSlaveMode0(dut, SCK, MOSI, CS, lambda v: bm.set_ui(MISO, v),
                          replies=[0xA5, 0x3C, 0xFF, 0x00, 0x81, 0x7E])
    await bm.load(prog("spi_master.s", HALF=half))
    await bm.run()
    slave.start()
    r1 = await spi_xfer(bm, [0x9F, 0x12, 0x34])
    r2 = await spi_xfer(bm, [0xFF, 0x00, 0x5A])
    slave.stop()
    return slave, r1, r2


@cocotb.test()
async def test_spi_master_mode0(dut):
    slave, r1, r2 = await run_spi(dut, half=5)
    assert slave.errors == [], slave.errors
    assert slave.transactions == [[0x9F, 0x12, 0x34], [0xFF, 0x00, 0x5A]], slave.transactions
    assert r1 == [0xA5, 0x3C, 0xFF] and r2 == [0x00, 0x81, 0x7E], (r1, r2)
    # within a byte SCK period is exactly 2*HALF cycles
    assert min(slave.sck_periods) == 10, slave.sck_periods


@cocotb.test()
async def test_spi_master_min_half(dut):
    """Fastest supported SCK (HALF=4, clk/8) still meets mode 0 and reads MISO correctly."""
    slave, r1, r2 = await run_spi(dut, half=4)
    assert slave.errors == [], slave.errors
    assert slave.transactions == [[0x9F, 0x12, 0x34], [0xFF, 0x00, 0x5A]]
    assert r1 + r2 == [0xA5, 0x3C, 0xFF, 0x00, 0x81, 0x7E]
    assert min(slave.sck_periods) == 8
