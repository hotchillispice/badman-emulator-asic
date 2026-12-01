# Design decisions

Each entry records what we chose, which alternatives we rejected, and why.
Spike 1 favours speed over polish; expect many of these to be revisited.

## D1: Test environment = Nix Python 3.13 + Icarus + venv (spike 1, phase "Environment")

**Chosen:** `scripts/env.sh` runs commands inside `nix shell nixpkgs#python313 nixpkgs#iverilog nixpkgs#gnumake`,
with a venv at `~/work/venv` holding `test/requirements.txt` (cocotb 2.0.1, pytest 8.4.2).
Usage: `scripts/env.sh make -C test`.

**Rejected:**
- `nixpkgs#python3`: it's Python 3.14 now, and cocotb 2.0.1's setup refuses anything above 3.13.
  `COCOTB_IGNORE_PYTHON_REQUIRES` would get around that, but it's unsupported, and we'd be debugging
  the simulator interface instead of the design.
- Installing system packages with apt: CLAUDE.md says to ask first, and it doesn't survive container
  rebuilds anyway. Nix plus a venv under `~/work` survives both.
- Bumping cocotb to a newer release: the repo pins 2.0.1 (that's what TT CI uses), so we match it.

**Notes:** The venv lives in `~/work/venv`, outside the repo, so it never gets committed. Icarus is 13.0.

## D2: Single-cycle, unpipelined core; all instructions 1 cycle (phase "Architecture")

**Chosen:** Fetch, decode, execute and writeback all happen in one clock. Program memory is
built from flops, which can be read combinationally, so this works.
**Rejected:**
- *Pipelined core:* it's faster, but taken branches cost extra cycles, which makes cycle counting
  harder and adds hazard logic. We only need ~60 MHz, and pin timing has to be exactly predictable.
- *Multi-cycle core (e.g. 2–4 cycles per instruction):* it would allow an SRAM macro, but it
  coarsens the timing resolution and makes counting harder.
- *Pure hardware peripherals (UART/SPI/I2C IP blocks):* the best timing per cell, but it fails
  the flexibility criterion for protocols nobody planned for.
- *PIO-style multiple state machines (as on the RP2040):* very flexible, but more design work than
  a spike can afford. **Revisit for spike 2**, e.g. two cores, or side-set pins.

## D3: Exact-length waits and registered outputs

**Chosen:** `WAIT n` / `WAITR` take exactly the stated number of cycles. Every output is a flop that
updates at the end of the instruction that writes it.
**Rejected:** a free-running timer with compare/interrupts (more state, and interrupts break
cycle counting), and combinational outputs (glitches, and timing that depends on the path).

## D4: 2-flop synchroniser on every input, including the host port

**Chosen:** `ui_in` and `uio_in` each pass through two flops. The host SPI is oversampled through the
same synchroniser, so the design has only one clock domain.
**Rejected:** clocking the host SPI directly from `HSCK`. That's faster, but it creates a second
clock domain, CDC to the register file, and more STA/precheck risk. The cost of our choice is that
HSCK must stay ≤ clk/8. That's fine, because loading speed doesn't matter.

## D5: Program memory = 128 × 16 flops, reset to 0

**Chosen:** 128 words from standard-cell flops, all reset by rst_n (as CLAUDE.md requires).
**Rejected:** an SRAM macro (complex to integrate on TT IHP, and its contents can't be reset), and
latches (smaller, but riskier in STA and gate-level sim). 64 words would likely be too few for I2C
with error handling. 256 words might fit the budget but doubles the area. We'll revisit after the
phase 5 size check.

## D6: 16-bit fixed instructions, 4-bit opcode, 16 × 8-bit registers

**Chosen:** a 16-bit word so encode/decode stays trivial. 8-bit data matches the byte-oriented
protocols. Bit-level pin ops (`SHOUT`/`SHIN` with MSB/LSB choice and an open-drain flag) make one
bit of UART/SPI/I2C cost one instruction.
**Rejected:** 8-bit instructions (too little space for a pin plus a register), 32-bit (doubles imem),
and a RISC-V subset (overkill, and bit-banging would cost several instructions per bit).
`r0` is a normal register, not hard-wired to zero, because LDI covers constants.

## D7: Host interface = SPI slave on 3 inputs + 1 output; registers double as the mailbox

**Chosen:** a 4-pin SPI port that can write imem, read/write registers, run/halt, and read status.
Data exchange with programs goes through the register file, with no separate data RAM.
**Rejected:**
- *Program from a parallel bus on uio:* faster, but it uses up the bidir pins needed for protocols.
- *Program from external SPI flash at boot:* needs a flash on the board, and the host still needs
  a data path.
- *Separate data FIFO/RAM:* more area and logic. Registers are enough for the spike.
  **Revisit:** streaming long transfers will need a FIFO.
Cost: ui[7:5] and uo[7] aren't available for protocols. Same-cycle write conflict: the host wins
(documented, and avoided by the mailbox convention).

## D8: Synchronous active-low reset; core halts after reset

**Chosen:** `always @(posedge clk) if (!rst_n) ...` for every flop. After reset the core is halted, so
the host has to load and start it.
**Rejected:** async reset (adds reset-tree/removal timing checks for little gain at TT clock rates),
and auto-run from address 0 after reset (an all-NOP imem would just spin, which is harmless, but
explicit run is easier to reason about and to test).

## D9: Tests only use the chip's pins ("front door"), with expected values from an independent model (phase "Core")

**Chosen:** Every cocotb test loads programs and reads results through the host SPI port, and checks pins
cycle by cycle with a recorder. Expected values come from a Python reference model and from
cycle counts derived from `architecture.md`, not from the RTL.
**Rejected:** backdoor loading by poking `imem` and peeking registers through hierarchical names.
That's faster, but it doesn't test the host interface, and it breaks on the gate-level netlist,
where internal names disappear. Cost: the full regression takes ~80 s in Icarus, mostly SPI traffic.
That's acceptable for now. If it grows, consider an optional backdoor for RTL-only tests.

## D10: Assembler = one-file Python, two passes, safe expression evaluator

**Chosen:** `tools/bmasm.py` with no dependencies. Labels, `.equ`, `.word`, and integer expressions
(`ast`-based, so no `eval`), with char literals for UART strings. Tests import it directly.
**Rejected:** a customasm/GNU-as macro definition (another tool for users to install, and we'd be
writing tests against someone else's tool), and Python's `eval` (unsafe on untrusted source).
Not yet supported: macros, `.org`, data tables. Fine for the spike.

## D11: Test clock 50 MHz = TT default CLOCK_PERIOD 20 ns; info.yaml clock_hz = 50 MHz

**Chosen:** keep the template's 20 ns period for both simulation and the flow, for now. Phase 5
synthesis will show the real timing margin; ~60 MHz may be reachable.
**Rejected:** targeting 60 MHz from the start. That would mean editing `config.json`, which the
template warns against, before we have any timing data.

## D12: Reserved encodings behave as NOP

**Chosen:** opcode F, ALU fns 11–15 and condition codes 5–15 do nothing (cc 5–15 never jump).
**Rejected:** a trap or halt on an illegal instruction (more logic and more host protocol for a spike).
Tests check the NOP behaviour, so a future ISA extension knows what old programs rely on.
