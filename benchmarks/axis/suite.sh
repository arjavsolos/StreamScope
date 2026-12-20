#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build/suite
files=()
while read -r hash src; do
    path=build/suite/$src
    if [ ! -f "$path" ]; then
        curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-axis/48ff7a7e2ef782cf778d47910cf85835c64b1bce/rtl/$src" -o "$path.tmp"
        mv "$path.tmp" "$path"
    fi
    echo "$hash  $path" | sha256sum -c -
    files+=("$path")
done < benchmarks/axis/suite.sha256
"$v" --binary -Wno-fatal --timing --trace -j 4 -Wno-PINMISSING -Wno-WIDTH --top-module suite --Mdir build/suite/obj benchmarks/axis/suite.sv "${files[@]}"
(cd build/suite && obj/Vsuite)
args=()
for path in "${files[@]}"; do
    name=$(basename "$path" .v)
    args+=(--interface "suite.$name.s" --interface "suite.$name.m")
    case "$name" in
        axis_adapter|axis_fifo_adapter) ;;
        *) args+=(--track "suite.$name.s" "suite.$name.m") ;;
    esac
done
python3 -m streamscope analyze build/suite/suite.vcd --clock suite.clk --reset-high suite.rst \
    "${args[@]}" --strict --require-drained --html build/suite/report.html --json build/suite/report.json
python3 - <<'PY'
import json
from pathlib import Path

report = json.loads(Path("build/suite/report.json").read_text())
if len(report["streams"])!=20 or len(report["paths"])!=8:
    raise SystemExit("Incomplete suite")
for stream in report["streams"]:
    s=stream["stats"]
    beats={16:960,32:512,64:256}[stream["width"]]
    if (s["bytes"],s["packets"],s["beats"])!=(1920,64,beats) or not s["stalled"]:
        raise SystemExit(f"Unexpected traffic on {stream['name']}: {s}")
for path in report["paths"]:
    if path["matched"]!=512 or path["flushed"]:
        raise SystemExit(f"Incomplete comparison: {path}")
print("PASS ten modules, 640 packets, 19200 output bytes")
PY
