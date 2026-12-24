#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
dir=build/axi_ram
mkdir -p "$dir"
src=$dir/axi_ram.v
rev=516bd5dadc3365b7f9e225d2af8fe0b8d804fe53
if [ ! -f "$src" ]; then
    curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-axi/$rev/rtl/axi_ram.v" -o "$src.tmp"
    mv "$src.tmp" "$src"
fi
echo "2eb669f3cd1fd912a74c024df3bea5765a3599eead1a007c63f19b6b185d55c4  $src" | sha256sum -c -
"$v" --binary --timing --trace -Wno-WIDTH -Wno-CASEINCOMPLETE -j 3 --Mdir "$dir/obj" --top-module bench benchmarks/axi_ram/bench.sv "$src" >"$dir/build.log"
for mode in clean cross corrupt paired paired_fault; do
    out=$dir/$mode
    mkdir -p "$out"
    (cd "$out" && ../obj/Vbench "+$mode" >sim.log)
    rm -f "$out/result.json"
    options=()
    if [[ $mode == paired* ]]; then options=(--depth 2 --limit 128); fi
    rc=0
    python3 -m streamscope axi4 "$out/bus.vcd" --clock bench.clk --reset-n bench.reset_n \
        --interface bench.s_axi --strict --readback --require-drained --fail-on-error "${options[@]}" --json "$out/result.json" >"$out/check.log" || rc=$?
    if [[ $mode == clean || $mode == paired ]]; then test "$rc" = 0; else test "$rc" = 1; fi
done
python3 - <<'PY'
import json
from pathlib import Path

for mode in ("clean","cross","corrupt"):
    report = json.loads((Path("build/axi_ram")/mode/"result.json").read_text())
    expected = []
    intervals = {}
    for channel,offset in (("aw",0),("ar",5)):
        txs = [t for t in report["transactions"] if t["channel"] == channel]
        if len(txs)!=18:
            raise SystemExit(f"Wrong {channel} burst count")
        intervals[channel] = [(t["address_edge"],t["response_edge"]) for t in txs]
        for n,t in enumerate(txs):
            address = n*1024 if n<17 else (0x8ffc if mode=="cross" else 0x8c00)
            beats = 1 << (n%9)
            if (t["address"],t["id"],t["beats"],t["received"],t["bytes_per_beat"],
                t["burst"],t["errors"]) != (address,(n+offset)%16,beats,beats,4,1,0):
                raise SystemExit(f"Wrong {channel} transaction {t}")
            if n==17 and mode=="cross":
                expected.append((channel,t["address_edge"],"boundary_4k"))
    if not any(max(a,b)<min(c,d) for a,c in intervals["aw"] for b,d in intervals["ar"]):
        raise SystemExit("Missing read/write overlap")
    if report["stats"]["checked_bytes"]!=4088 or report["stats"]["skipped_bytes"]:
        raise SystemExit("Incomplete readback coverage")
    if mode=="corrupt":
        event, = report["events"]
        if (event["address"],event["beat"],event["expected"],event["actual"])!=(8362,43,0,1):
            raise SystemExit(f"Wrong readback diagnosis {event}")
        expected.append(("r",event["edge"],"readback"))
    actual = [(e["channel"],e["edge"],e["kind"]) for e in report["events"]]
    if actual!=expected or any(report["pending"].values()) or report["held"]:
        raise SystemExit(f"Unexpected outcome {report['counts']}")
    print("PASS",mode,"36 bursts, 1022 words each direction",actual)
PY
work=$(mktemp -d "$dir/repro.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
python3 -m streamscope repro "$dir/corrupt/bus.vcd" "$work/case" \
    --clock bench.clk --reset-n bench.reset_n --interface bench.s_axi
python3 -m streamscope replay "$work/case" --junit "$work/check.xml"
python3 - "$work" <<'PY'
import json, sys
from pathlib import Path
case = json.loads((Path(sys.argv[1])/"case"/"case.json").read_text())
if case["expected"]["address"] != 8362 or case["edges"] >= case["original"]["edge"]:
    raise SystemExit("RAM replay lost address or failed to trim the prefix")
PY
python3 benchmarks/axi_ram/randomized.py "$dir"
python3 benchmarks/axi_ram/paired.py "$dir"

"$v" --binary --timing --trace -Wno-WIDTH -Wno-CASEINCOMPLETE -j 3 \
    --Mdir "$dir/bank_obj" --top-module banks benchmarks/axi_ram/banks.sv "$src" >"$dir/bank-build.log"
for mode in clean fault; do
    out=$dir/banks-$mode
    mkdir -p "$out"
    (cd "$out" && ../bank_obj/Vbanks "+$mode" >sim.log)
    rm -f "$out/result.json"
    rc=0
    python3 -m streamscope axi4 "$out/bus.vcd" --clock banks.clk --reset-n banks.reset_n \
        --interface banks.s_axi --strict --readback --require-drained --fail-on-error \
        --depth 2 --json "$out/result.json" >"$out/check.log" || rc=$?
    if [ "$mode" = clean ]; then test "$rc" = 0; else test "$rc" = 1; fi
done
python3 benchmarks/axi_ram/banks.py "$dir"
