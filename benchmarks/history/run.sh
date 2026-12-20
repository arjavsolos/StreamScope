#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build/history
run_case() {
    local label=$1 rev=$2 digest=$3
    local src=build/history/$rev.v dir=build/history/$label
    if [ ! -f "$src" ]; then
        curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-axis/$rev/rtl/axis_adapter.v" -o "$src.tmp"
        mv "$src.tmp" "$src"
    fi
    echo "$digest  $src" | sha256sum -c -
    mkdir -p "$dir"
    "$v" --binary --timing --trace -Wno-WIDTH -j 3 --Mdir "$dir/obj" --top-module history benchmarks/history/keep.sv "$src" >"$dir/build.log"
    (cd "$dir" && obj/Vhistory)
    python3 -m streamscope analyze "$dir/run.vcd" --clock history.clk --reset-high history.rst \
        --interface history.bypass.s --interface history.bypass.m \
        --interface history.packed_out.s --interface history.packed_out.m \
        --track history.packed_out.s history.packed_out.m --track history.bypass.s history.bypass.m --json "$dir/result.json" --html "$dir/report.html"
}
run_case before 10b6d2f5bc50f965d6aee213415b60f1f9af58e5 4b9b6649f12e374c24d36f2d42680ecf1f38cca8ae4fda7fd68dbf722b6c8140
run_case after c1c3dc0b66e98a186878b32a4d65cdcd00eaa358 42e8a1289d4aa2dfd90785c983d3f5790c9c4a2cb957cfd42ea1d39435032c67
python3 - <<'PY'
import json
from pathlib import Path
for label in ("before","after"):
    report=json.loads(Path(f"build/history/{label}/result.json").read_text())
    ports={p["name"]:p for p in report["streams"]}
    for name in ("bypass","packed_out"):
        for side in ("s","m"):
            port=ports[f"history.{name}.{side}"]
            stats=port["stats"]
            beats=8 if name=="packed_out" and side=="m" else 32
            size=0 if label=="before" and side=="m" else 32
            if port["counts"] or (stats["beats"],stats["packets"],stats["bytes"])!=(beats,4,size):
                raise SystemExit(f"Unexpected {label} result: {port}")
    packed,link=report["paths"]
    if label=="before":
        fault=packed["first_problem"]
        if not fault or fault["actual"]!="TLAST" or fault["expected"]!=1 or fault["output_keep"]!=0:
            raise SystemExit("Missing byte-level TKEEP diagnosis")
    elif packed["matched"]!=32 or packed["matched_packets"]!=4 or packed["pending"] or packed["first_problem"]:
        raise SystemExit("Fixed conversion failed byte comparison")
    problem=link["first_problem"]
    if label=="before":
        if not problem or (problem["edge"],problem["expected"]["tkeep"],problem["actual"]["tkeep"])!=(4,1,0):
            raise SystemExit("Missing expected bypass TKEEP mismatch")
    elif problem or link["matched"]!=32 or link["pending"]:
        raise SystemExit("Fixed bypass failed comparison")
print("PASS reproduced upstream TKEEP defect and verified correction")
PY
