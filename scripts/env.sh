#!/usr/bin/env bash
# Run a command inside the test environment (Python 3.13 + Icarus Verilog + cocotb venv).
# Usage: scripts/env.sh make -C test        (or no args for an interactive shell)
# cocotb 2.0.1 supports Python <= 3.13, so nixpkgs#python3 (3.14) does NOT work.
set -euo pipefail
VENV="${VENV:-$HOME/work/venv}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -x "$VENV/bin/python" ]; then
  nix shell nixpkgs#python313 -c python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q -r "$HERE/test/requirements.txt"
fi
[ $# -eq 0 ] && set -- bash
exec nix shell nixpkgs#python313 nixpkgs#iverilog nixpkgs#gnumake -c bash -c 'export PATH="$0/bin:$PATH" VIRTUAL_ENV="$0"; exec "$@"' "$VENV" "$@"
