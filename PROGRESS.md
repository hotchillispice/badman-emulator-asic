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

## Phase 5: Size check ✅ (2026-12-01)
**Done**
- `scripts/synth_ihp.sh` (+ `synth/synth_ihp.ys.in`, `synth/sta.tcl`): fetches the IHP **sg13cmos5l** stdcell liberty
  (public IHP-Open-PDK, commit `e73adb40`) into `~/work/pdk`, synthesises with Yosys 0.71 + ABC, and runs OpenSTA.
  Takes ~3 s. Output goes to `~/work/synth/out/`. Logged in `~/work/experiments.csv`. Decision D17.

**Result (IHP sg13cmos5l, typ 1.20 V 25 °C, synthesis only):**
| Block | Cells | Area µm² | Share |
|---|---:|---:|---:|
| `badman_imem` (128×16 flops + read mux) | 10,065 | 177,466 | **82 %** |
| `badman_core` | 911 | 10,491 | 7 % |
| `badman_regfile` | 893 | 16,088 | 7 % |
| `badman_host_if` | 377 | 6,624 | 3 % |
| `badman_sync` | 65 | 1,865 | 1 % |
| **Total** | **12,311** | **212,534** | |

- **Budget:** 12.3K of ~32K cells = **38 %**. By area, it's ~21 % of the 8×4 die (32 × 202×155 µm ≈ 1.0 mm², using the
  template's tile size), or ~35 % of TT's default 60 % placement density. Room to spare for spike 2.
- 2,343 flops, all `dfrbpq_1`. The library has no enable/sync-reset flops, so each needs extra mux/AOI logic.
  That's why the generic Yosys count (8,707) understates IHP.
- **Timing: not verified.** Pre-placement STA fails (slow corner WNS −29.7 ns), because nets are unbuffered. A PC bit
  drives 661 loads (the imem read mux). The high-fanout stages are 42 of the 49.5 ns. The remaining logic is ~7 ns, so
  20 ns looks plausible once buffered, but that's an estimate.

**Problems hit**
- The IHP PDK isn't in the container (only sky130 in `~/.ciel`). Per your choice I fetched only the sg13cmos5l liberty files.
- The first count was inflated by 2,343 per-flop tie cells (`hilomap` without `-singleton`). Fixed.

**Not done**
- No full place-and-route, so no GDS, precheck or real timing. TT's IHP flow is tt-gds-action@ttihp27a with
  LibreLane 3.1.0.dev4. That needs the full sg13cmos5l PDK (on the host or in `~/work/pdk`) and a matching loadout.
- No gate-level simulation yet (needs the hardened netlist).

**Suggested next steps**
1. Get the real flow running (LibreLane 3.1.0.dev4 + full sg13cmos5l PDK) to get GDS, timing and precheck.
2. Mutation check of the test suite (still no RTL bugs found).
3. Spike-2 decisions, now with data: imem is 82 % of the design. Options: latches, an SRAM macro (`sg13cmos5l_sram`
   exists in the PDK), or smaller/shared program storage across several PIO-style engines.

## Phase 6: Tiny Tapeout checks ✅ (2026-12-02)
**Done**
- `docs/info.md`: How it works / How to test / External hardware, written from architecture.md. `info.yaml` already had
  title, description, language, clock and pinout (phase 3); the author is yours.
- Reproduced TT's CI locally with the same versions (D18): tt-support-tools main @01145c35, LibreLane 3.1.0.dev4, PDK
  ihp-sg13cmos5l @89d42ee6.

**Results**
| Check | Result |
|---|---|
| `tt_tool --check-docs` | ✅ passed |
| `tt_tool --create-user-config` (incl. port check) | ✅ |
| RTL tests, Python 3.11 + `cocotb_tools.check_results` (as test.yaml) | ✅ 38/38 |
| LibreLane hardening (72 min) | ✅ exit 0 |
| Timing @ 50 MHz, all 3 corners | ✅ setup WNS +0.37 ns (slow 1.08 V 125 °C), hold WNS +0.11 ns (fast); TNS 0 |
| Magic DRC / LVS / antenna / routing DRC | ✅ 0 / 0 / 0 / 0 |
| Max cap / max slew (electrical, not checked by precheck) | ⚠️ 45 / 5 violations on resizer fanout buffers (≤30 % over 0.3 pF) |
| `tt_tool --create-tt-submission` | ✅ |
| TT precheck (tt-support-tools precheck.py, PDK 89d42ee6, pinned KLayout/Magic) | ✅ **passed**: all 10 checks, incl. KLayout SG13CMOS5L DRC (0 errors, 33 rule groups), pin, boundary, layer, cell-name, Verilog checks. Took 52 min single-threaded |
| Gate-level tests on the final `.nl.v` (as gl_test) | ✅ 38/38, `check_results` OK, 971 s |

- The GDS that precheck checked and the netlist that GL tested are byte-identical to `final/` (md5 checked).
- Size after P&R: 17,597 cells excluding fill/tap (2,343 flops, 3,517 buffers, 2,365 hold-delay cells), 25.7 % utilisation,
  1.21 mm² core, 8.9 mW total power (typ).
- Artefacts (container paths): GDS `~/work/designs/badman-tt/tt_submission/tt_um_badman_emulator.gds`; render
  `~/work/designs/badman-tt/gds_render_q.png` (pngquant, as CI does) and `gds_render_preview.png` (2400 px); precheck
  reports `~/work/designs/badman-tt/precheck_reports/`; LibreLane run `~/work/designs/badman-tt/src/runs/tt-cmos5l-spike1-r1/`.

**Problems hit and fixed (environment only, no design changes)**
- `tt_tool --harden` needs Docker. Ran the identical LibreLane command from a Nix loadout instead.
- tt-support-tools needs Python 3.11 (numpy 1.26.4 has no 3.13 wheels). Its pip wheels also needed libstdc++, expat and cairo from Nix
  (`~/work/tt/ttpy` wrapper).
- precheck needs a TT-submission layout (`info.yaml` above `tt_submission/`) and the `PDK` env var. Without it, it
  silently looks for sky130 files.

**Ready to push.** Repo changes this phase: `docs/info.md`, `PROGRESS.md`, `docs/decisions.md` (D18), `.gitignore`. No RTL,
test or flow-config changes were needed, so CI should reproduce these results.

**Watch-outs for CI**
- Slow-corner setup margin is only 0.37 ns at 50 MHz. Don't raise `clock_hz` without re-hardening. ~60 MHz won't close as-is.
- The precheck's KLayout DRC is single-threaded (TT's `thr=1`): 52 min here, ~47 of them in "connectivity setup". Expect a long precheck job in CI.
- Max-cap/slew warnings will show in the GDS summary. They don't block precheck, but they're worth fixing in spike 2
  (e.g. stricter `DESIGN_REPAIR_MAX_CAP_PCT`, or restructuring imem fanout).

## Open questions for spike 2
_Note: the user specified this list in a Claude Code prompt (2026-12-01); Claude added it to this file._
1. Program memory in flip-flops (128×16) is likely the biggest block. Check it in phase 5.
   **Phase 5 answer:** yes. 10,065 of 12,311 cells (82 %).
2. A single core can't do full-duplex UART or two protocols at once. This is the main flexibility gap,
   and multiple PIO-style state machines (D2) are the candidate fix.
3. The SPI loader permanently uses ui[7:5] and uo[7]. Consider sharing those pins with protocols while
   the core runs.

