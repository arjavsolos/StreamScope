#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
bash benchmarks/ethernet/run.sh
mkdir -p build/formats
for format in vcd fst; do
    flag=--trace
    if [ "$format" = fst ]; then flag=--trace-fst; fi
    dir=build/formats/$format
    mkdir -p "$dir"
    sed "s/ethernet.vcd/ethernet.$format/g" benchmarks/ethernet/insert.sv >"$dir/insert.sv"
    "$v" --binary "$flag" --timing -j 3 -Wno-WIDTH -Wno-CASEINCOMPLETE --top-module ethernet --Mdir "$dir/obj" "$dir/insert.sv" build/eth/axis_eth_fcs_insert.v build/eth/lfsr.v >"$dir/build.log"
    (cd "$dir" && obj/Vethernet)
    python3 -m streamscope analyze "$dir/ethernet.$format" --clock ethernet.clk --reset-high ethernet.rst \
        --interface ethernet.s_axis --interface ethernet.m_axis --strict --require-drained \
        --transform ethernet.s_axis ethernet.m_axis ethernet --json "$dir/report.json" --no-html
    rm -f "$dir/ports.sv.tmp"
    python3 -m streamscope assertions "$dir/ethernet.$format" --interface ethernet.s_axis --out "$dir/ports.sv.tmp"
    mv "$dir/ports.sv.tmp" "$dir/ports.sv"
done
cmp build/formats/{vcd,fst}/report.json
cmp build/formats/{vcd,fst}/ports.sv
echo "PASS identical VCD and FST Ethernet reports and assertions"
