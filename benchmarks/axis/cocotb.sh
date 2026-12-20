#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
bindir=$(python3 -c 'import sysconfig; print(sysconfig.get_path("purelib")+"/verilator/bin")')
export PATH="$bindir:$PATH"
unset TESTCASE COCOTB_TEST_FILTER
mkdir -p build/coco
(
    cd build/coco
    url=https://raw.githubusercontent.com/alexforencich/verilog-axis/48ff7a7e2ef782cf778d47910cf85835c64b1bce
    if [ ! -f test_axis_register.py ]; then
        curl -fsSL "$url/tb/axis_register/test_axis_register.py" -o test.tmp
        mv test.tmp test_axis_register.py
    fi
    echo '46fd1f60b14f9057694251aa2fc31ea155d54a970adb57197ecf179380e8d0cb  test_axis_register.py' | sha256sum -c -
    if [ ! -f axis_register.v ]; then
        curl -fsSL "$url/rtl/axis_register.v" -o rtl.tmp
        mv rtl.tmp axis_register.v
    fi
    grep '  axis_register.v$' ../../benchmarks/axis/sha256 | sha256sum -c -
    rm -f results.xml dump.vcd
    make -f ../../benchmarks/axis/upstream.mk -j 2
)
python3 -m streamscope analyze build/coco/dump.vcd --clock axis_register.clk --reset-high axis_register.rst --interface axis_register.s_axis --interface axis_register.m_axis --track axis_register.s_axis axis_register.m_axis --strict --require-drained --json build/coco/report.json --html build/coco/report.html
python3 - <<'PY'
import json
from xml.etree import ElementTree
from pathlib import Path

root = Path("build/coco")
cases = ElementTree.parse(root/"results.xml").findall(".//testcase")
if len(cases)!=9 or any(len(case) for case in cases):
    raise SystemExit("Expected nine passing upstream tests without skips")
report = json.loads((root/"report.json").read_text())
link, = report["paths"]
for stream in report["streams"]:
    s = stream["stats"]
    if s["packets"]!=837 or not s["stalled"] or s["beats"]!=link["matched"]:
        raise SystemExit(f"Unexpected stream metrics {s}")
if link["flushed"] or link["pending"] or link["first_problem"]:
    raise SystemExit("Incomplete path comparison")
print("PASS 9 upstream tests, 837 packets and",link["matched"],"matched transfers")
PY
