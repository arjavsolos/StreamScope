#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build
"$v" --lint-only -Wall -Wno-UNUSEDSIGNAL rtl/*.sv
"$v" --binary --timing -j 2 --top-module tb_axil --Mdir build/bus rtl/*.sv tests/tb_axil.sv >build/bus.log
build/bus/Vtb_axil
python3 verify.py
bash driver_test.sh
yowasp-yosys -s synth_axil.ys >build/synthesis.log
tail -28 build/synthesis.log
"$v" --lint-only -Wall ip/axis_pair.sv
"$v" --binary --timing -j 2 --top-module tb_pair --Mdir build/pair ip/axis_pair.sv tests/tb_pair.sv >build/pair.log
build/pair/Vtb_pair
yowasp-yosys -p 'read_verilog -sv ip/axis_pair.sv; synth -top axis_pair; check -assert; log PAIR_COMPLETE' >build/pair-synthesis.log
grep -qx PAIR_COMPLETE build/pair-synthesis.log
python3 dashboard/test_viewer.py
bash proof.sh
"$v" --lint-only -Wall rtl/axis_monitor.sv examples/stream_selftest.sv
"$v" --binary --timing -j 2 --top-module tb_selftest --Mdir build/selftest rtl/axis_monitor.sv examples/stream_selftest.sv tests/tb_selftest.sv >build/selftest.log
build/selftest/Vtb_selftest
yowasp-yosys -p 'read_verilog -sv rtl/axis_monitor.sv examples/stream_selftest.sv; synth -top stream_selftest; check -assert; log SELFTEST_COMPLETE' >build/selftest-synthesis.log
grep -qx SELFTEST_COMPLETE build/selftest-synthesis.log
run_trace_test() {
    local top=$1
    shift
    "$v" --binary --timing -j 2 --top-module "$top" --Mdir "build/$top" "$@" "tests/$top.sv" >"build/$top.log"
    "build/$top/V$top"
}
run_trace_test tb_traffic trace/stream_traffic.sv
run_trace_test tb_ring trace/trace_ring.sv
run_trace_test tb_trace rtl/axis_monitor.sv trace/*.sv
bash estimate.sh axis_trace
grep -Eq '^[[:space:]]+[1-9][0-9]*[[:space:]]+RAMB(18|36)E1$' build/ring-map.log
run_trace_test tb_capture rtl/axis_monitor.sv trace/*.sv ip/trace_axil.sv ip/streamscope_trace.v
yowasp-yosys -p 'read_verilog -sv rtl/axis_monitor.sv trace/*.sv ip/trace_axil.sv; hierarchy -check -top trace_axil; proc; check -assert; log TRACE_OK' >build/probe.log
grep -qx TRACE_OK build/probe.log
cc -std=c11 -Wall -Wextra -Werror sw/read_trace.c -o build/read_trace
python3 tests/test_reader.py
"$v" --binary --timing -j 2 --top-module tb_capture -GDEMO=0 --Mdir build/passive rtl/axis_monitor.sv trace/*.sv ip/trace_axil.sv ip/streamscope_trace.v tests/tb_capture.sv >build/passive.log
build/passive/Vtb_capture
