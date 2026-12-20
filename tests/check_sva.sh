#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build
work=$(mktemp -d build/sva.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
python3 -m streamscope demo "$work/input.vcd"
python3 -m streamscope assertions "$work/input.vcd" --out "$work/checker.sv"
cat >"$work/test.sv" <<'SV'
module test;
    bit clk,reset_n,tvalid,tready,tlast;
    bit [3:0] tkeep;
    bit [31:0] tdata;
    streamscope_checker checker_dut(.*);
    task automatic tick;
        #5 clk=1; #5 clk=0;
    endtask
    initial begin
        tick(); reset_n=1; tvalid=1; tdata=1; tkeep=1; tick();
        tdata=$test$plusargs("fail") ? 2 : 257;
        tready=1; tick();
        $finish;
    end
endmodule
SV
"$v" --binary --assert --timing -j 2 --top-module test --Mdir "$work/obj" "$work/checker.sv" "$work/test.sv" >"$work/build.log"
"$work/obj/Vtest" >"$work/clean.log"
ulimit -c 0
if "$work/obj/Vtest" +fail >"$work/fault.log" 2>&1; then
    echo "Expected byte 0 failure" >&2
    exit 1
fi
grep -q 'byte_0' "$work/fault.log" || { cat "$work/fault.log"; exit 1; }
echo 'PASS generated checker accepts disabled byte changes and rejects enabled ones'
