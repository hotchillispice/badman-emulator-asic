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
