#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
v=$(command -v verilator || command -v verilator-cli)
rev=f82caeb7f7d89427f05e9af5ed31e0675efe0d83
dir=build/gpio
mkdir -p "$dir"
src=$dir/apb_gpio.sv
if [ ! -f "$src" ]; then
    curl -fsSL "https://raw.githubusercontent.com/pulp-platform/apb_gpio/$rev/rtl/apb_gpio.sv" -o "$src.tmp"
    mv "$src.tmp" "$src"
fi
echo "1e271914da4d25c87acd12121dde60a6ed955033870fd7a6730b2c9bafcbcaef  $src" | sha256sum -c -
"$v" --binary -Wno-CASEINCOMPLETE --timing --trace -j 3 --Mdir "$dir/obj" --top-module bench benchmarks/gpio/bench.sv "$src" >"$dir/build.log"
(cd "$dir" && obj/Vbench)
python3 -m streamscope apb "$dir/bus.vcd" --interface bench --strict --require-drained --json "$dir/result.json"
python3 - "$dir/result.json" <<'PY'
import json
import sys
from pathlib import Path

result = json.loads(Path(sys.argv[1]).read_text())
actual = [(t["address"], t["write"], t["data"], t["wait"], t["error"])
          for t in result["transactions"]]
expected = [(12, write, 0xa50f0000 ^ (1 << i), 0, 0)
            for i in range(32) for write in (1, 0)]
if actual != expected:
    raise SystemExit("GPIO transaction mismatch")
print("PASS 32 GPIO writes and 32 reads")
PY

"$v" --binary -Wno-CASEINCOMPLETE --timing --trace -j 3 --Mdir "$dir/wait_obj" \
    --top-module wait_bench benchmarks/gpio/wait_bench.sv "$src" >"$dir/wait-build.log"
(cd "$dir" && wait_obj/Vwait_bench)
args=(apb "$dir/waits.vcd" --interface wait_bench --clock wait_bench.pclk
      --reset-n wait_bench.presetn --strict --require-drained --limit 512)
python3 -m streamscope "${args[@]}" --json "$dir/waits.json"
rm -f "$dir/rejected.json"
rc=0
python3 -m streamscope "${args[@]}" --fail-on-error --json "$dir/rejected.json" || rc=$?
test "$rc" = 1
python3 benchmarks/gpio/check_waits.py "$dir"
