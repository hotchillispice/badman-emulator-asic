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

**Next: Phase 4, Protocols**: UART TX/RX, SPI master, I2C master programs, plus standards-based checkers.

## Open questions for spike 2
_Note: the user specified this list in a Claude Code prompt (2026-12-01); Claude added it to this file._
1. Program memory in flip-flops (128×16) is likely the biggest block. Check it in phase 5.
2. A single core can't do full-duplex UART or two protocols at once. This is the main flexibility gap,
   and multiple PIO-style state machines (D2) are the candidate fix.
3. The SPI loader permanently uses ui[7:5] and uo[7]. Consider sharing those pins with protocols while
   the core runs.

## Phase 4: Protocols (UART, SPI, I2C programs + standards-based checkers) ⏳
## Phase 5: Size check (synthesis cell count vs ~32K budget) ⏳
