#!/usr/bin/env bash
# Linux release gate. Use a disposable checkout because the RTL suite rebuilds results.
set -euo pipefail
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
unset PYTHONOPTIMIZE
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python3 -m pip install --no-deps --no-build-isolation --target "$work/package" .
(
    cd "$work"
    PYTHONPATH="$work/package" python3 -m streamscope quickstart
)
CHECK_FST=1 bash tests/check_wave.sh --rtl
bash benchmarks/history/run.sh
for suite in register zipcpu axil_ram axi_ram gpio apb_cdc; do
    bash "benchmarks/$suite/run.sh"
done
python3 -m benchmarks.validation.generated
python3 -m benchmarks.validation.external
python3 -m benchmarks.parity.check
bash check.sh
echo 'PASS StreamScope simulation release gate'
