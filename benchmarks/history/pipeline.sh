#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
bash benchmarks/history/run.sh
bash benchmarks/history/pause.sh
work=$(mktemp -d build/history/check.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
check() {
    local label=$1 capture=$2 top=$3 port=$4 db="$work/test.db" rc=0
    python3 -m streamscope analyze "$capture" --clock "$top.clk" --reset-high "$top.rst" \
        --interface "$port.s" --interface "$port.m" --no-html --db "$db"
    python3 -m streamscope pipeline "$db" "$port.s" "$port.m" --strict --json > "$capture.pipeline.json" || rc=$?
    rm "$db"
    if [ "$label" = before ]; then test "$rc" = 1; else test "$rc" = 0; fi
    python3 - "$capture.pipeline.json" "$label" "$port" <<'PY'
import json, sys
path, label, port = sys.argv[1:]
with open(path) as f:
    result = json.load(f)
link, = result["links"]
old = label == "before"
fifo = port == "pause_case"
expected = {"pause_case.m": {"withdrawn": 1}} if old and fifo else {}
if result["findings"] != expected or result["passed"] == old:
    raise SystemExit(result)
if old and not fifo:
    issue = link["issue"]
    if link["matched"] or "keep" not in issue["changed"] or issue["actual"]["edge"] != 4:
        raise SystemExit(link)
elif link["issue"] or link["matched"] != (8 if fifo else 32):
    raise SystemExit(link)
print("PASS", port, label, link["matched"], "matched", expected)
PY
}
for label in before after; do
    check "$label" "build/history/$label/run.vcd" history history.bypass
    check "$label" "build/pause/$label/pause.vcd" pause_case pause_case
done
