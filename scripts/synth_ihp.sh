#!/usr/bin/env bash
# Size check: synthesise src/ against the IHP sg13cmos5l standard cells (Yosys + ABC), then OpenSTA.
# The liberty files come from the public IHP-Open-PDK repo at a pinned commit and are cached in
# $PDK_DIR (default ~/work/pdk). Output goes to $OUT (default ~/work/synth/out).
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
COMMIT=e73adb4045731ddec21634146d536380057f6a26
PDK_DIR="${PDK_DIR:-$HOME/work/pdk}"
LIBDIR="$PDK_DIR/ihp-sg13cmos5l-${COMMIT:0:8}/sg13cmos5l_stdcell/lib"
OUT="${OUT:-$HOME/work/synth/out}"
STA="${STA:-/nix/store/g119ksxxjhq190g79gkbqbpbg9zmvp0m-opensta/bin/sta}"  # from the stock LibreLane loadout
mkdir -p "$LIBDIR" "$OUT"
for c in typ_1p20V_25C slow_1p08V_125C; do
  f="$LIBDIR/sg13cmos5l_stdcell_$c.lib"
  [ -s "$f" ] || curl -sfL -o "$f" \
    "https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/$COMMIT/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_$c.lib"
done
sed -e "s|@LIB@|$LIBDIR/sg13cmos5l_stdcell_typ_1p20V_25C.lib|g" -e "s|@SRC@|$HERE/src|g" -e "s|@OUT@|$OUT|g" \
  "$HERE/synth/synth_ihp.ys.in" > "$OUT/synth_ihp.ys"
nix shell nixpkgs#yosys -c yosys -q -l "$OUT/yosys.log" "$OUT/synth_ihp.ys"
if [ -x "$STA" ]; then LIBDIR="$LIBDIR" OUT="$OUT" "$STA" -exit "$HERE/synth/sta.tcl" > "$OUT/sta.log" 2>&1 || true; fi
echo "== IHP sg13cmos5l (typ 1.20V 25C), commit ${COMMIT:0:8}"
grep -E "^=== | cells$|Chip area" "$OUT/stat_hier.txt"
grep -E "^=== corner|^wns|^tns" "$OUT/sta.log" 2>/dev/null || true
