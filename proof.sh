#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
mkdir -p build
log=build/proof.log
if ! yowasp-yosys -s formal/monitor.ys >"$log" 2>&1 || ! grep -q 'no model found: SUCCESS' "$log"; then
    tail -40 "$log" >&2
    exit 1
fi
echo 'PASS bounded monitor proof (12 steps)'
