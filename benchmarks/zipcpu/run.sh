#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
rev=2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b
dir=build/zip
mkdir -p "$dir"
src=$dir/skidbuffer.v
if [ ! -f "$src" ]; then
    curl -fsSL "https://raw.githubusercontent.com/ZipCPU/wb2axip/$rev/rtl/skidbuffer.v" -o "$src.tmp"
    mv "$src.tmp" "$src"
fi
echo "ed1fda9192563fd7fd7033b564e8cf47ad6cb63ba4f578ed2c302037d47a5389  $src" | sha256sum -c -
"$v" --binary --timing --trace -j 3 --Mdir "$dir/obj" --top-module chain benchmarks/zipcpu/chain.sv "$src" >"$dir/build.log"
(cd "$dir" && obj/Vchain)
work=$(mktemp -d "$dir/run.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
python3 -m streamscope analyze "$dir/chain.vcd" --clock chain.clk --reset-high chain.rst \
    --map benchmarks/zipcpu/pins.json --pressure source middle sink --json "$dir/pressure.json" --strict --db "$work/run.db" --html "$dir/report.html"
python3 -m streamscope pipeline "$work/run.db" source middle sink --strict --json >"$dir/links.json"
cat "$dir/links.json"
# The registered stage must be the only link to exceed a five-cycle budget.
rc=0
python3 -m streamscope pipeline "$work/run.db" source middle sink --strict --max-latency 5 --json >"$dir/budget.json" || rc=$?
test "$rc" = 1
python3 - "$dir" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
flow = json.loads((root/"pressure.json").read_text())["pressure"]
if flow["matches"] != 64 or flow["source_starts"] != 64 or len(flow["starts"]) != 64 or any(
        b-a != 1 or c-b != 1 for a,b,c in flow["starts"]):
    raise SystemExit("Unexpected backpressure timing")
links = json.loads((root/"links.json").read_text())["links"]
if [(link["matched"], link["max_latency"]) for link in links] != [(512,5),(512,6)]:
    raise SystemExit(links)
first, second = json.loads((root/"budget.json").read_text())["links"]
if first["issue"] or second["issue"]["reason"] != "latency exceeded":
    raise SystemExit("Wrong latency diagnosis")
print("PASS 512 transfers, five-cycle budget exceeded only on middle -> sink")
PY
python3 -m streamscope list "$dir/chain.vcd" --suggest-map "$work/auto.json"
python3 -m streamscope analyze "$dir/chain.vcd" --clock chain.clk --reset-high chain.rst \
    --map "$work/auto.json" --strict --db "$work/auto.db" --no-html
python3 - "$work" <<'PY'
import sqlite3, sys
from pathlib import Path
root = Path(sys.argv[1])
def transfers(name):
    db = sqlite3.connect(root/name)
    try:
        rows = {}
        for stream, *beat in db.execute("SELECT * FROM beats ORDER BY stream,beat"):
            rows.setdefault(stream, []).append(beat)
        return sorted(rows.values())
    finally:
        db.close()
if transfers("run.db") != transfers("auto.db"):
    raise SystemExit("Discovered transfers disagree with reference pin map")
print("PASS automatic mapping matches reference transfers")
PY
