#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build/eth
fetch() {
    local file=build/eth/$1.v
    if [ ! -f "$file" ]; then
        curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-ethernet/77320a9471d19c7dd383914bc049e02d9f4f1ffb/rtl/$1.v" -o "$file.tmp"
        mv "$file.tmp" "$file"
    fi
    echo "$2  $file" | sha256sum -c -
}
fetch axis_eth_fcs_insert 864c9d4d5cc3607b38ba5ca3f6c75c930d2dee690663b504f1952bb9e717d981
fetch lfsr 5502c8203b0dfc7246c1a2de93e60c199ded3c1d7840b106350d714f72a9a079
"$v" --binary --trace --timing -j 3 -Wno-WIDTH -Wno-CASEINCOMPLETE --top-module ethernet --Mdir build/eth/obj benchmarks/ethernet/insert.sv build/eth/axis_eth_fcs_insert.v build/eth/lfsr.v >build/eth/compile.log
(cd build/eth && obj/Vethernet)
python3 -m streamscope analyze build/eth/ethernet.vcd --clock ethernet.clk --reset-high ethernet.rst \
    --transform ethernet.s_axis ethernet.m_axis ethernet --require-drained \
    --interface ethernet.s_axis --interface ethernet.m_axis --strict --require stall_release \
    --json build/eth/result.json --html build/eth/report.html
PYTHONPATH=. python3 benchmarks/ethernet/check.py
