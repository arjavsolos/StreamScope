#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
mkdir -p build
report=build/xc7.log
if ! yowasp-yosys -s synth_xc7.ys >"$report" 2>&1 || ! grep -qx XC7_COMPLETE "$report"; then
    tail -20 "$report" >&2
    echo "Incomplete synthesis. See $report" >&2
    exit 1
fi
tail -32 "$report"
