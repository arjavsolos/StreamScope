#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
bash driver_test.sh
exec python3 dashboard/run.py --simulate "$@"
