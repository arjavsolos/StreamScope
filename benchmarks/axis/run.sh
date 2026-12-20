#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
rev=48ff7a7e2ef782cf778d47910cf85835c64b1bce
mkdir -p build/upstream
(
    cd build/upstream
    for src in axis_register.v axis_pipeline_register.v axis_fifo.v; do
        if [ ! -f "$src" ]; then
            curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-axis/$rev/rtl/$src" -o "$src.tmp"
            mv "$src.tmp" "$src"
        fi
    done
    sha256sum -c ../../benchmarks/axis/sha256
)
"$v" --binary --timing --trace -j 2 -Wno-PINMISSING -Wno-WIDTH --top-module bench --Mdir build/axis_bench benchmarks/axis/bench.sv build/upstream/axis_{register,pipeline_register,fifo}.v
for mode in clean inject; do
    (cd build/upstream && ../axis_bench/Vbench "+$mode" && mv run.vcd "$mode.vcd")
    rc=0
    python3 -m streamscope analyze "build/upstream/$mode.vcd" --clock bench.clk --reset-high bench.rst \
        --interface bench.in --interface bench.mid --interface bench.out \
        --track bench.in bench.mid --track bench.mid bench.out --strict --require-drained \
        --packet-size 8 --json "build/upstream/$mode.json" --html "build/upstream/$mode.html" || rc=$?
    if [ "$mode" = clean ]; then test "$rc" = 0; else test "$rc" = 1; fi
done
python3 - <<'PY'
import json
from pathlib import Path
for mode in ("clean","inject"):
    report=json.loads(Path(f"build/upstream/{mode}.json").read_text())
    for port in report["streams"]:
        s=port["stats"]
        assert not port["counts"] and s["stalled"]>0
        assert (s["beats"],s["packets"],s["bytes"])==(1024,128,3840)
    first,second=report["paths"]
    assert first["matched"]==1024 and not first["first_problem"]
    if mode=="clean":
        assert second["matched"]==1024 and not second["first_problem"]
    else:
        fault=second["first_problem"]
        assert second["matched"]==511 and fault["edge"]==952
        assert (fault["expected"]["tdata"],fault["actual"]["tdata"])==(511,510)
print("PASS upstream baseline and localized corruption")
PY
