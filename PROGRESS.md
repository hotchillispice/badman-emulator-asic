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

**Next: Phase 2, Architecture**
- `docs/architecture.md`: ISA, program loading, pin usage.

## Phase 2: Architecture ⏳
## Phase 3: Core (RTL, assembler, per-instruction tests, rename to tt_um_badman_emulator) ⏳
## Phase 4: Protocols (UART, SPI, I2C programs + standards-based checkers) ⏳
## Phase 5: Size check (synthesis cell count vs ~32K budget) ⏳
