#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
v=$(command -v verilator || command -v verilator-cli)
rev=48ff7a7e2ef782cf778d47910cf85835c64b1bce
dir=build/register
mkdir -p "$dir"
src=$dir/axis_register.v
if [ ! -f "$src" ]; then
    curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-axis/$rev/rtl/axis_register.v" -o "$src.tmp"
    mv "$src.tmp" "$src"
fi
echo "599fde2d6c2d806643bbffb7c444297e69a71871f962d4b741ec1914342e0d39  $src" | sha256sum -c -
"$v" --binary --timing --trace -j 3 --Mdir "$dir/obj" --top-module bench benchmarks/register/bench.sv "$src" >"$dir/build.log"
(cd "$dir" && obj/Vbench)
python3 -m streamscope analyze "$dir/register.vcd" --clock bench.clk --reset-high bench.rst \
    --track bench.s_axis bench.m_axis --require-drained --strict --packet-size 8 --no-html --json "$dir/run.json"
python3 - "$dir/run.json" <<'PY'
import json
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text())
path, = report["paths"]
if (path["matched"], path["pending"], path["peak"]) != (512, 0, 2):
    raise SystemExit(path)
streams = {s["name"]:s["stats"] for s in report["streams"]}
for name in ("bench.s_axis", "bench.m_axis"):
    stats = streams[name]
    if (stats["beats"], stats["packets"], stats["bytes"], stats["longest"]) != (512, 64, 1920, 5):
        raise SystemExit(stats)
print("PASS 512 matched beats, 64 packets with partial final beats")
PY
