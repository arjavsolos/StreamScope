#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
mkdir -p build
cc -std=c99 -Wall -Wextra -Werror -x c -fsyntax-only sw/telemetry.h
"$v" --cc --exe --build -j 2 --top-module axis_monitor_axil --Mdir build/driver rtl/*.sv "$PWD/tests/driver.cpp" >build/driver.log
build/driver/Vaxis_monitor_axil
python3 - <<'PY'
import json
from pathlib import Path
def snapshots(path):
    return [json.loads(row) for row in Path(path).read_text().splitlines()]
if snapshots("build/snapshots.jsonl") != snapshots("results/snapshots.jsonl"):
    raise SystemExit("Telemetry differs from reference snapshots")
PY
build/driver/Vaxis_monitor_axil --quick
