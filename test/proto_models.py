# SPDX-License-Identifier: Apache-2.0
"""Protocol checkers / bus models, written from the protocol definitions (not from src/):

* UART 8N1: line idles high (mark); frame = start bit (0), 8 data bits LSB first, stop bit (1);
  a receiver samples each bit in its middle.
* SPI mode 0 (CPOL=0, CPHA=0): SCK idles low; data is sampled on the rising SCK edge and changed
  on the falling edge; the slave presents its first MISO bit when CS_N falls; MSB first.
* I2C (NXP UM10204 rev. 7): open-drain SCL/SDA with pull-ups (wired-AND). START = SDA falls while
  SCL high; STOP = SDA rises while SCL high; otherwise SDA changes only while SCL is low. Data
  bit is valid while SCL is high. 9 clocks per byte: 8 data bits MSB first + ack (0 = ACK).
  First byte after START = 7-bit address + R/W (1 = read). Fast-mode timing limits, Table 10.

All models work on per-clock samples taken at the falling edge of the system clock (outputs of the
DUT change on rising edges, so falling-edge samples are stable). One sample = one clock cycle.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge


# ============================================================================ UART


@dataclass
class UartFrame:
    start: int            # sample index of the start edge
    data: int
    framing_ok: bool      # start bit 0 in its middle and stop bit 1 in its middle
    timing_errors: list   # edges inside the frame that are not on a bit boundary (+-tol)


def uart_decode(trace: list[int], bit: int, tol: int = 0) -> list[UartFrame]:
    """Decode 8N1 frames from a per-cycle trace of the TX line."""
    frames = []
    i = 1
    n = len(trace)
    while i < n:
        if not (trace[i - 1] == 1 and trace[i] == 0):
            i += 1
            continue
        s = i
        mid = lambda k: s + int((k + 0.5) * bit)  # noqa: E731  middle of bit k (0 = start)
        if mid(9) >= n:
            break
        data = sum(trace[mid(1 + b)] << b for b in range(8))
        framing_ok = trace[mid(0)] == 0 and trace[mid(9)] == 1
        errs = []
        for p in range(s + 1, s + 9 * bit + 1):  # up to and including the edge into the stop bit
            if trace[p] != trace[p - 1]:
                off = (p - s) % bit
                if min(off, bit - off) > tol:
                    errs.append(p - s)
        frames.append(UartFrame(s, data, framing_ok, errs))
        i = mid(9)
    return frames


async def uart_drive(dut_setter, clk, data: list[int], bit: float, stop_bits=None, gap: int = 0):
    """Drive 8N1 frames. dut_setter(v) sets the line. bit may be fractional (baud mismatch).
    stop_bits: optional per-frame stop-bit value (0 makes a framing error)."""
    t = 0.0
    done = 0

    async def hold(v, length):
        nonlocal t, done
        dut_setter(v)
        t += length
        cycles = round(t) - done
        done += cycles
        await ClockCycles(clk, cycles)

    for k, byte in enumerate(data):
        await hold(0, bit)
        for b in range(8):
            await hold((byte >> b) & 1, bit)
        await hold(1 if stop_bits is None else stop_bits[k], bit)
        dut_setter(1)
        if gap:
            await hold(1, gap)


# ============================================================================ SPI (mode 0)


class SpiSlaveMode0:
    """SPI mode-0 slave. Pins: sck/mosi/cs_n read from uo_out bits, miso written via set_miso.
    Records received bytes per transaction and checks mode-0 rules."""

    def __init__(self, dut, sck: int, mosi: int, cs_n: int, set_miso, replies: list[int]):
        self.dut = dut
        self.sck, self.mosi, self.cs = sck, mosi, cs_n
        self.set_miso = set_miso
        self.replies = list(replies)
        self.transactions: list[list[int]] = []
        self.errors: list[str] = []
        self.sck_periods: list[int] = []
        self._task = None

    def start(self):
        self._task = cocotb.start_soon(self._run())
        return self

    def stop(self):
        self._task.cancel()

    async def _run(self):
        dut = self.dut
        prev = None
        cyc = 0
        last_mosi_change = -10**9
        last_rise = None
        shift_in = 0
        nbits = 0
        out_byte = 0
        cur = None
        while True:
            await FallingEdge(dut.clk)
            cyc += 1
            v = int(dut.uo_out.value)
            sck, mosi, cs = (v >> self.sck) & 1, (v >> self.mosi) & 1, (v >> self.cs) & 1
            if prev is None:
                prev = (sck, mosi, cs)
                continue
            psck, pmosi, pcs = prev
            prev = (sck, mosi, cs)
            if mosi != pmosi:
                last_mosi_change = cyc
                if sck != psck and sck == 1:
                    self.errors.append(f"cycle {cyc}: MOSI changed on the rising SCK edge")
            if pcs == 1 and cs == 0:  # transaction begins
                if sck != 0:
                    self.errors.append(f"cycle {cyc}: CS_N fell while SCK high (CPOL=0)")
                cur = []
                self.transactions.append(cur)
                nbits = 0
                shift_in = 0
                out_byte = self.replies[0] if self.replies else 0  # peek; consumed on 1st rise
                self.set_miso((out_byte >> 7) & 1)
            elif pcs == 0 and cs == 1:  # transaction ends
                if sck != 0:
                    self.errors.append(f"cycle {cyc}: CS_N rose while SCK high")
                if nbits % 8:
                    self.errors.append(f"cycle {cyc}: CS_N rose mid-byte ({nbits % 8} bits)")
                cur = None
                continue
            if cs == 1:
                if sck != psck:
                    self.errors.append(f"cycle {cyc}: SCK toggled while CS_N high")
                continue
            if psck == 0 and sck == 1:  # rising: sample MOSI
                if cyc - last_mosi_change < 1:
                    self.errors.append(f"cycle {cyc}: no MOSI setup time")
                if last_rise is not None:
                    self.sck_periods.append(cyc - last_rise)
                last_rise = cyc
                if nbits % 8 == 0 and self.replies:  # first clock of a byte: its reply is now used
                    self.replies.pop(0)
                shift_in = ((shift_in << 1) | mosi) & 0xFF
                nbits += 1
                if nbits % 8 == 0:
                    cur.append(shift_in)
            elif psck == 1 and sck == 0:  # falling: shift out next MISO bit
                if nbits % 8 == 0:  # present the MSB of the next byte (if the master goes on)
                    out_byte = self.replies[0] if self.replies else 0
                    self.set_miso((out_byte >> 7) & 1)
                else:
                    self.set_miso((out_byte >> (7 - nbits % 8)) & 1)


# ============================================================================ I2C


# UM10204 Table 10, Fast-mode minimums, in ns
FAST_MODE = dict(tLOW=1300, tHIGH=600, tSU_STA=600, tHD_STA=600, tSU_STO=600, tBUF=1300,
                 tSU_DAT=100, fSCL_max_hz=400_000)


@dataclass
class I2cBus:
    """Wired-AND I2C bus with pull-ups + an addressable register-pointer slave + a checker.

    The master is the DUT: SCL/SDA are pulled low when uio_oe[bit]=1 and uio_out[bit]=0.
    The slave behaves like a small EEPROM: write = [pointer, data...]; read returns mem[pointer++].
    """

    dut: object
    clk_ns: int
    scl_bit: int = 0
    sda_bit: int = 1
    address: int = 0x50
    stretch_cycles: int = 0           # hold SCL low this long after each ack the slave drives
    limits: dict = field(default_factory=lambda: dict(FAST_MODE))

    def __post_init__(self):
        self.mem = [0] * 256
        self.ptr = 0
        self.events: list[tuple] = []
        self.errors: list[str] = []
        self.scl_highs: list[int] = []
        self._task = None

    def start(self):
        self._task = cocotb.start_soon(self._run())
        return self

    def stop(self):
        self._task.cancel()

    # ---- helpers
    def _err(self, cyc, msg):
        self.errors.append(f"cycle {cyc}: {msg}")

    def _check_min(self, cyc, name, cycles):
        ns = cycles * self.clk_ns
        if ns < self.limits[name]:
            self._err(cyc, f"{name} = {ns} ns < {self.limits[name]} ns")

    async def _run(self):
        dut = self.dut
        sl_sda_low = False      # slave pulls SDA low
        sl_scl_low = 0          # slave stretch countdown
        scl = sda = 1
        cyc = 0
        t_scl_rise = t_scl_fall = t_sda_change = t_start = t_stop = None
        t_last_scl_rise = None
        # slave protocol state
        state = "IDLE"          # IDLE | ADDR | WRITE | READ | IGNORE
        nbit = 0                # SCL rising edges in the current 9-bit frame
        shift = 0
        rw = 0
        first_write = True
        out_byte = 0
        acking = False
        dut.uio_in.value = 0b11
        while True:
            await FallingEdge(dut.clk)
            cyc += 1
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            for b, name in ((self.scl_bit, "SCL"), (self.sda_bit, "SDA")):
                if (oe >> b) & 1 and (out >> b) & 1:
                    self._err(cyc, f"master drives {name} high (push-pull) on an open-drain bus")
            m_scl_low = (oe >> self.scl_bit) & 1 and not (out >> self.scl_bit) & 1
            m_sda_low = (oe >> self.sda_bit) & 1 and not (out >> self.sda_bit) & 1
            if sl_scl_low:
                sl_scl_low -= 1
            nscl = 0 if (m_scl_low or sl_scl_low) else 1
            nsda = 0 if (m_sda_low or sl_sda_low) else 1
            pscl, psda = scl, sda
            scl, sda = nscl, nsda
            dut.uio_in.value = (scl << self.scl_bit) | (sda << self.sda_bit)

            # ---------------- checker: conditions and timing
            if sda != psda:
                if scl == 1 and pscl == 1:
                    if sda == 0:  # START (or repeated START)
                        if t_scl_rise is not None:
                            self._check_min(cyc, "tSU_STA", cyc - t_scl_rise)
                        if t_stop is not None and state == "IDLE":
                            self._check_min(cyc, "tBUF", cyc - t_stop)
                        # a repeated START comes after a full frame; its own SCL rise looks
                        # like bit 1 to a slave (UM10204 3.1.10), so nbit 0, 1 or 9 is legal
                        if state in ("ADDR", "WRITE", "READ") and nbit not in (0, 1, 9):
                            self._err(cyc, f"START inside a byte (bit {nbit})")
                        self.events.append(("START",))
                        t_start = cyc
                        state, nbit, shift, first_write = "ADDR", 0, 0, True
                        sl_sda_low = False
                    else:  # STOP
                        if t_scl_rise is not None:
                            self._check_min(cyc, "tSU_STO", cyc - t_scl_rise)
                        self.events.append(("STOP",))
                        t_stop = cyc
                        t_start = None
                        state, nbit = "IDLE", 0
                        sl_sda_low = False
                elif scl != pscl:
                    self._err(cyc, "SDA and SCL changed in the same cycle (no hold/setup margin)")
                t_sda_change = cyc

            if scl == 1 and pscl == 0:  # SCL rising
                if t_scl_fall is not None:
                    self._check_min(cyc, "tLOW", cyc - t_scl_fall)
                if t_sda_change is not None and state != "IDLE" and t_sda_change > (t_scl_fall or 0):
                    self._check_min(cyc, "tSU_DAT", cyc - t_sda_change)
                if t_last_scl_rise is not None and state != "IDLE":
                    period_ns = (cyc - t_last_scl_rise) * self.clk_ns
                    if period_ns < 1e9 / self.limits["fSCL_max_hz"]:
                        self._err(cyc, f"SCL period {period_ns} ns > {self.limits['fSCL_max_hz']} Hz")
                t_scl_rise = t_last_scl_rise = cyc
                # slave: sample SDA
                if state in ("ADDR", "WRITE", "READ"):
                    nbit += 1
                    if nbit <= 8 and state in ("ADDR", "WRITE"):
                        shift = ((shift << 1) | sda) & 0xFF
                    elif nbit == 9 and state == "READ":
                        self.events.append(("RD", out_byte, sda))  # master ack bit
                        if sda == 1:
                            state = "IGNORE"  # NACK: master is done, wait for STOP/START
            elif scl == 0 and pscl == 1:  # SCL falling
                if t_start is not None:  # first SCL fall after a START
                    self._check_min(cyc, "tHD_STA", cyc - t_start)
                    t_start = None
                if t_scl_rise is not None:
                    hi = cyc - t_scl_rise
                    self.scl_highs.append(hi)
                    self._check_min(cyc, "tHIGH", hi)
                t_scl_fall = cyc
                # slave: drive SDA for the next bit
                if nbit == 8 and state == "ADDR":
                    rw = shift & 1
                    acking = (shift >> 1) == self.address
                    self.events.append(("ADDR", shift >> 1, "R" if rw else "W", 0 if acking else 1))
                    sl_sda_low = acking
                    if acking and self.stretch_cycles:
                        sl_scl_low = self.stretch_cycles
                elif nbit == 8 and state == "WRITE":
                    self.events.append(("WR", shift, 0))
                    if first_write:
                        self.ptr = shift
                        first_write = False
                    else:
                        self.mem[self.ptr] = shift
                        self.ptr = (self.ptr + 1) & 0xFF
                    sl_sda_low = True
                    acking = True
                    if self.stretch_cycles:
                        sl_scl_low = self.stretch_cycles
                elif nbit == 8 and state == "READ":
                    sl_sda_low = False  # release for the master's ack
                elif nbit == 9:
                    sl_sda_low = False
                    nbit = 0
                    shift = 0
                    if state == "ADDR":
                        if not acking:
                            state = "IGNORE"
                        elif rw:
                            state = "READ"
                        else:
                            state = "WRITE"
                    if state == "READ":
                        out_byte = self.mem[self.ptr]
                        self.ptr = (self.ptr + 1) & 0xFF
                        sl_sda_low = not (out_byte >> 7) & 1
                elif state == "READ" and 1 <= nbit <= 7:
                    sl_sda_low = not (out_byte >> (7 - nbit)) & 1
