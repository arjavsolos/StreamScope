#!/usr/bin/env bash
# Run the software-only regression anywhere, plus a simulator replay on request.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -d .venv ]; then source .venv/bin/activate; fi
python3 -m unittest discover -s tests -p 'test_wave*.py'
mkdir -p build
work=$(mktemp -d build/wave.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
python3 -m streamscope demo "$work/input.vcd" --trials 128 --clean
python3 -m streamscope analyze "$work/input.vcd" --strict --no-html --json "$work/base.json"
python3 -m streamscope demo "$work/inject.vcd" --trials 128
expect_regression() {
    local rc=0
    "$@" >"$work/findings.txt" || rc=$?
    if [ "$rc" != 1 ]; then
        cat "$work/findings.txt"
        echo "Expected findings exit 1, received $rc" >&2
        exit 1
    fi
}
expect_regression python3 -m streamscope analyze "$work/inject.vcd" --strict --html "$work/report.html" --json "$work/new.json"
expect_regression python3 -m streamscope compare "$work/base.json" "$work/new.json"
echo "PASS clean run and regression gates"
if [ "${1:-}" != "--rtl" ]; then exit 0; fi
v=$(command -v verilator || command -v verilator-cli)
sed '/^module tb_trace;/a\    initial begin $dumpfile("real.vcd"); $dumpvars(0,tb_trace); end' tests/tb_trace.sv >"$work/dump.sv"
"$v" --binary --trace --timing -j 2 --top-module tb_trace --Mdir "$work/obj" rtl/axis_monitor.sv trace/*.sv "$work/dump.sv" >"$work/compile.log"
(cd "$work" && obj/Vtb_trace)
python3 -m streamscope analyze "$work/real.vcd" --clock tb_trace.clk --reset-n tb_trace.reset_n --interface tb_trace --no-html --json "$work/rtl.json"
python3 - "$work/rtl.json" <<'PY'
import json,sys
with open(sys.argv[1]) as f:
    data = json.load(f)
events = data["streams"][0]["events"]
assert [(e["edge"],e["kind"]) for e in events] == [(819,"withdrawn"),(1376,"control"),(1933,"payload")],events
print("PASS RTL trigger alignment")
PY
if [ "${CHECK_FST:-0}" = 1 ]; then
    sed 's/real.vcd/real.fst/' "$work/dump.sv" >"$work/fst.sv"
    "$v" --binary --trace-fst --timing -j 2 --top-module tb_trace --Mdir "$work/fstobj" rtl/axis_monitor.sv trace/*.sv "$work/fst.sv" >"$work/fst.log"
    (cd "$work" && fstobj/Vtb_trace)
    python3 -m streamscope analyze "$work/real.fst" --clock tb_trace.clk --reset-n tb_trace.reset_n --interface tb_trace --no-html --json "$work/fst.json"
    cmp "$work/rtl.json" "$work/fst.json"
    echo "PASS identical fault windows in VCD and FST"
fi
bash tests/check_sva.sh
