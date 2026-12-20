#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build/pause
run_case() {
    local label=$1 rev=$2 digest=$3
    local src=build/pause/$rev.v dir=build/pause/$label
    if [ ! -f "$src" ]; then
        curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-axis/$rev/rtl/axis_fifo.v" -o "$src.tmp"
        mv "$src.tmp" "$src"
    fi
    echo "$digest  $src" | sha256sum -c -
    mkdir -p "$dir"
    "$v" --binary --timing --trace -Wno-WIDTH -Wno-PINMISSING -j 3 --Mdir "$dir/obj" --top-module pause_case benchmarks/history/pause.sv "$src" >"$dir/build.log"
    (cd "$dir" && obj/Vpause_case)
    local rc=0
    python3 -m streamscope analyze "$dir/pause.vcd" --clock pause_case.clk --reset-high pause_case.rst \
        --interface pause_case.s --interface pause_case.m --track pause_case.s pause_case.m \
        --strict --require-drained --json "$dir/result.json" --html "$dir/report.html" || rc=$?
    if [ "$label" = before ]; then test "$rc" = 1; else test "$rc" = 0; fi
}
run_case before 7823b916bfd298441d5fdabf0b03d0ae8dc210e8 7d1ea178349654c92f2ac4823620004abe067b37f9fbd09fcff97fe00db6e19c
run_case after e493c6cdb4fd20939b7b9a613e9ab6fd7395ada2 cb7d05672272356af90f5217400ce868b299ddcc4d837a2394fb7d5155400dc9
python3 - <<'PY'
import json
from pathlib import Path
from streamscope.vcd import VCD
for label,ack in (("before",12),("after",20)):
    root=Path("build/pause")/label
    result=json.loads((root/"result.json").read_text())
    ports={p["name"]:p for p in result["streams"]}
    out=ports["pause_case.m"]
    expected={"withdrawn":1} if label=="before" else {}
    if ports["pause_case.s"]["counts"] or out["counts"]!=expected:
        raise SystemExit("Unexpected protocol findings")
    if expected and out["events"][0]["edge"]!=12:
        raise SystemExit("Wrong withdrawal edge")
    link,=result["paths"]
    if link["matched"]!=8 or link["pending"] or link["first_problem"]:
        raise SystemExit("Accepted data changed")
    with (root/"pause.vcd").open() as file:
        v=VCD(file)
        pin=v.names["pause_case.pause_ack"]
        edges=v.edges(v.names["pause_case.clk"],{pin})
        high=[n for n,(_,s) in enumerate(edges,1) if s.get(pin)=="1"]
        if high!=list(range(ack,24)):
            raise SystemExit(f"Unexpected pause timing {high}")
print("PASS premature pause reproduced and corrected with all eight words preserved")
PY
