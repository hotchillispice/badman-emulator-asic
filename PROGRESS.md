# Progress: Badman Emulator, spike 1

## Phase 1: Environment ✅ (2026-12-01)
**Done**
- `scripts/env.sh`: one-command test environment (Nix Python 3.13 + Icarus 13.0 + gnumake, venv at `~/work/venv`
  with cocotb 2.0.1 / pytest 8.4.2). Creates the venv on first use.
- The template cocotb test (`test/test.py::test_project`) passes: `scripts/env.sh make -C test`.
- Started `docs/decisions.md` (D1).

**Problems hit**
- `nixpkgs#python3` is 3.14, and cocotb 2.0.1 won't install on it. Fixed by using `python313`.
- `make` isn't in the base image, so I added `nixpkgs#gnumake` to the shell.

## Phase 2: Architecture ✅ (2026-12-01)
**Done**
- `docs/architecture.md`: single-cycle core, 16-bit ISA (15 opcodes), 16×8 registers, 128×16 flop imem,
  exact-length WAIT/WAITR/WAITPIN, registered outputs, 2-FF synchronised inputs, open-drain on uio,
  SPI host port (ui[7:5] + uo[7]) for loading/mailbox/control, pin map for the examples.
- Decisions D2–D8 in `docs/decisions.md`.

**Open questions / risks**
- 128-word imem in flops: probably ~3–6K cells. We'll know in phase 5.
- The host and core share the register file. "Host wins" on a collision is simple but crude.
- No FIFO, so longer transfers need host polling. Fine for the spike.
- Pin 7 of the output space is the host MISO, which slightly wastes a pin number. Acceptable.

## Phase 3: Core ✅ (2026-12-01)
**Done**
- RTL in `src/`, in small modules: `badman_sync` (2-FF sync), `badman_host_if` (SPI slave), `badman_imem`
  (128×16 flops), `badman_regfile` (16×8, host write wins), `badman_core` (single-cycle core), and `project.v` (top).
  Every flop resets synchronously via rst_n. Verilator `-Wall` lint is clean.
- Renamed the top `tt_um_example` → `tt_um_badman_emulator` in `info.yaml`, `src/project.v` and `test/tb.v`.
  Also filled info.yaml's title, description, clock_hz (50 MHz), source list and pinout. **The author field is
  left for you.**
- `tools/bmasm.py`: assembler (labels, `.equ`, `.word`, expressions, char literals, listing/hex output).
- Tests:
  - `test/test.py`: 6 host/reset tests (reset state with no X, register round-trip at two SCK rates,
    load/run/status, halt/resume, rst_n mid-run clears pins/regs/imem).
  - `test/test_isa.py`: 21 tests covering every instruction, incl. flags, reserved encodings, and cycle-exact
    timing (WAIT 1…4095, WAITR, DJNZ/JMP, PIN back-to-back, SHOUT bit timing, WAITPIN latency = 4).
  - `test/test_asm.py`: 60 pytest cases for assembler encodings and errors.
  - Run: `scripts/env.sh make -C test` (~80 s) and `scripts/env.sh python -m pytest test/test_asm.py`.
- Decisions D9–D12. architecture.md clarified (reserved ALU fns, WAIT 0) and gained a toolchain section.

**Problems hit**
- The first test run had 3 failures, all in the tests: the SHOUT marker pin stayed high from the previous
  program, and PORTR read the host pins while the test was still driving SPI. No RTL bugs found so far.
  That's either good news or a sign the tests are weak; a mutation check is on the list.
- `COCOTB_TEST_FILTER` with `|` or `(` breaks cocotb's Makefile (not quoted). Run filters one at a time.
- Interaction between the host and the program: the RUN command takes effect while CS_N is still low, so a
  program that reads ui[7:5] right away sees host traffic. Documented in the test. Point 3 of the spike-2
  questions is related.

**Not done / known gaps**
- No test yet for a host/core write collision on the same register (behaviour: the host wins).
- No mutation testing yet: we don't know how many injected bugs the tests catch.
- Gate-level simulation not run (needs the hardening flow, phase 5+).

## Phase 4: Protocols ✅ (2026-12-01)
**Done**
- Example programs in `examples/` (each header documents pins, mailbox registers and exact timing):
  | Program | Words | What it does |
  |---|---|---|
  | `uart_tx.s` | 14/128 | 8N1 TX, baud set by the host at runtime; data bits exactly BIT cycles |
  | `uart_rx.s` | 23/128 | 8N1 RX, mid-bit sampling, false-start rejection, framing-error and overrun counters |
  | `spi_master.s` | 21/128 | mode 0, MSB first, full duplex, multi-byte transactions; SCK = clk/(2·HALF), HALF ≥ 4 |
  | `i2c_master.s` | 74/128 | START/STOP/repeated START, write with ACK check, read with ACK/NACK, clock stretching, ~340 kHz |
- `test/proto_models.py`: checkers written from the protocol definitions (not from src/). See D14.
- Tests (`test_uart.py` 5, `test_spi.py` 2, `test_i2c.py` 4):
  - UART TX at 115200 and 1 Mbaud (same binary). Every edge lies exactly on the bit grid (0-cycle tolerance).
  - UART RX at nominal and ±3 % baud error, back-to-back frames plus overrun, framing error plus recovery, and
    glitch rejection.
  - SPI at HALF=5 and HALF=4: mode-0 rules (CPOL, MOSI never changes on a rising edge, CS framing), exact
    SCK period, and correct MISO data.
  - I2C: write/read with repeated START, NACK on a wrong address, slave clock stretching (300 cycles), and
    UM10204 Fast-mode timing checks on every edge. Plus a negative test showing the checker catches a
    too-fast clock.
- `test/test_models.py`: pytest checks of the UART decoder itself.
- Assembler: `defines` / `-D` now override `.equ` (used to sweep HALF and Q in the tests).
- Decisions D13–D16.

**Bugs found**
- **Program bug (uart_rx.s):** after a framing error, the rest of the bad stop bit was taken as a new start bit,
  producing a phantom 0xFF. Fixed by waiting for idle, and added false-start rejection (D15).
- Two bugs in my own checkers (SPI reply consumed one byte early; I2C repeated START flagged as "START inside
  a byte"), fixed against the standards' wording. Still no RTL bugs.

**Limitations seen (spike-2 input)**
- A single core means no full-duplex UART and only one protocol at a time (spike-2 question 2 confirmed).
- No CALL/RET makes I2C long (D16).
- All uo pins reset to 0. So SPI CS_N is *asserted* from reset until the program runs `PIN CS, 1`. Spike 2 needs
  configurable pin reset levels, or examples should use a uio pin (released at reset) for CS.
- SPI SCK is limited to clk/8, because MISO goes through the input synchroniser.
- The host mailbox costs ~200 cycles per register access over SPI. It's fine for UART at 115200 or I2C at
  ~340 kHz, but a byte-at-a-time handshake can't stream back-to-back at high rates. That needs a FIFO.

**Next: Phase 5, Size check** (synthesis cell count vs the ~32K-cell budget).

## Open questions for spike 2
_Note: the user specified this list in a Claude Code prompt (2026-12-01); Claude added it to this file._
1. Program memory in flip-flops (128×16) is likely the biggest block. Check it in phase 5.
2. A single core can't do full-duplex UART or two protocols at once. This is the main flexibility gap,
   and multiple PIO-style state machines (D2) are the candidate fix.
3. The SPI loader permanently uses ui[7:5] and uo[7]. Consider sharing those pins with protocols while
   the core runs.

## Phase 4: Protocols (UART, SPI, I2C programs + standards-based checkers) ⏳
## Phase 5: Size check (synthesis cell count vs ~32K budget) ⏳
