# SPDX-License-Identifier: Apache-2.0
"""Shared cocotb helpers for the Badman Emulator (cocotb 2.x API).

Everything goes through the chip's real pins: programs are loaded and registers read through the
host SPI port (ui[7:5] / uo[7]), so the same tests also work on the gate-level netlist.
"""

from __future__ import annotations

import os
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from bmasm import assemble  # noqa: E402

CLK_NS = 20  # 50 MHz, matches src/config.json CLOCK_PERIOD

HCS_N, HSCK, HMOSI = 7, 6, 5  # ui_in bits
HMISO = 7                     # uo_out bit

CMD_WIMEM, CMD_WREG, CMD_RREG, CMD_CTL, CMD_STAT = 1, 2, 3, 4, 5


class Badman:
    def __init__(self, dut, sck_div: int = 8):
        assert sck_div >= 8 and sck_div % 2 == 0, "host SCK must be <= clk/8"
        self.dut = dut
        self.half = sck_div // 2
        self.ui = 1 << HCS_N  # CS_N idle high, everything else low

    # ---------------- basics ----------------
    async def start(self, reset_cycles: int = 10):
        dut = self.dut
        cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
        dut.ena.value = 1
        dut.ui_in.value = self.ui
        dut.uio_in.value = 0
        dut.rst_n.value = 0
        await ClockCycles(dut.clk, reset_cycles)
        dut.rst_n.value = 1
        await ClockCycles(dut.clk, 2)

    def set_ui(self, bit: int, v: int):
        if v:
            self.ui |= 1 << bit
        else:
            self.ui &= ~(1 << bit)
        self.dut.ui_in.value = self.ui

    def uo(self) -> int:
        return int(self.dut.uo_out.value)

    # ---------------- host SPI (mode 0, MSB first) ----------------
    async def spi(self, data: list[int]) -> list[int]:
        clk = self.dut.clk
        replies = []
        self.set_ui(HSCK, 0)
        self.set_ui(HCS_N, 0)
        await ClockCycles(clk, self.half)
        for byte in data:
            r = 0
            for i in range(7, -1, -1):
                self.set_ui(HMOSI, (byte >> i) & 1)
                await ClockCycles(clk, self.half)
                r = (r << 1) | ((self.uo() >> HMISO) & 1)  # sample on the rising edge
                self.set_ui(HSCK, 1)
                await ClockCycles(clk, self.half)
                self.set_ui(HSCK, 0)
            replies.append(r)
        await ClockCycles(clk, self.half)
        self.set_ui(HCS_N, 1)
        self.set_ui(HMOSI, 0)
        await ClockCycles(clk, 4)  # let the last command land
        return replies

    async def write_imem(self, addr: int, word: int):
        await self.spi([CMD_WIMEM, addr, (word >> 8) & 0xFF, word & 0xFF])

    async def write_reg(self, reg: int, val: int):
        await self.spi([CMD_WREG, reg, val & 0xFF])

    async def read_reg(self, reg: int) -> int:
        return (await self.spi([CMD_RREG, reg, 0]))[2]

    async def read_regs(self, regs=range(16)) -> dict[int, int]:
        return {r: await self.read_reg(r) for r in regs}

    async def ctl(self, run: bool, reset: bool = False):
        await self.spi([CMD_CTL, (2 if reset else 0) | (1 if run else 0)])

    async def status(self) -> tuple[bool, int]:
        r = await self.spi([CMD_STAT, 0, 0])
        return bool(r[1] & 0x80), r[2] & 0x7F

    # ---------------- programs ----------------
    async def load(self, prog, regs: dict[int, int] | None = None):
        """prog: assembly source text or a list of words."""
        words = assemble(prog) if isinstance(prog, str) else list(prog)
        await self.ctl(run=False)
        for a, w in enumerate(words):
            await self.write_imem(a, w)
        for r, v in (regs or {}).items():
            await self.write_reg(r, v)
        return words

    async def run(self):
        await self.ctl(run=True, reset=True)

    async def wait_halt(self, max_polls: int = 200, gap: int = 50):
        for _ in range(max_polls):
            running, pc = await self.status()
            if not running:
                return pc
            await ClockCycles(self.dut.clk, gap)
        raise AssertionError("program did not HALT")

    async def run_prog(self, prog, regs=None, max_polls: int = 200) -> dict[int, int]:
        """Load, run to HALT, return all 16 registers."""
        await self.load(prog, regs)
        await self.run()
        await self.wait_halt(max_polls)
        return await self.read_regs()


class Recorder:
    """Samples (uo_out, uio_out, uio_oe) once per clock (at the falling edge, i.e. stable)."""

    def __init__(self, dut):
        self.dut = dut
        self.samples: list[tuple[int, int, int]] = []
        self._task = None

    def start(self):
        self._task = cocotb.start_soon(self._run())
        return self

    def stop(self):
        if self._task:
            self._task.cancel()

    async def _run(self):
        while True:
            await FallingEdge(self.dut.clk)
            d = self.dut
            self.samples.append((int(d.uo_out.value), int(d.uio_out.value), int(d.uio_oe.value)))

    def bit(self, which: int, bit: int) -> list[int]:
        return [(s[which] >> bit) & 1 for s in self.samples]

    def uo_bit(self, bit):
        return self.bit(0, bit)

    def uio_bit(self, bit):
        return self.bit(1, bit)

    def oe_bit(self, bit):
        return self.bit(2, bit)


def edges(trace: list[int]) -> list[tuple[int, int]]:
    """List of (cycle index, new value) for every change in a sampled bit trace."""
    return [(i, trace[i]) for i in range(1, len(trace)) if trace[i] != trace[i - 1]]


async def setup(dut, **kw) -> Badman:
    bm = Badman(dut, **kw)
    await bm.start()
    return bm


async def rising(dut):
    await RisingEdge(dut.clk)
