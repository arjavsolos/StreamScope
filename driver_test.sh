#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build
cc -std=c99 -Wall -Wextra -Werror -x c -fsyntax-only sw/streamscope.h
"$v" --cc --exe --build -j 2 --top-module axis_monitor_axil --Mdir build/driver rtl/*.sv "$PWD/tests/driver.cpp" >build/driver.log
build/driver/Vaxis_monitor_axil
