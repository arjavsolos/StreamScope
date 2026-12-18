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
