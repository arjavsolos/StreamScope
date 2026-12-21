#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -d .venv ]; then source .venv/bin/activate; fi
v=$(command -v verilator || command -v verilator-cli)
dir=build/axil_ram
mkdir -p "$dir"
src=$dir/axil_ram.v
rev=516bd5dadc3365b7f9e225d2af8fe0b8d804fe53
if [ ! -f "$src" ]; then
    curl -fsSL "https://raw.githubusercontent.com/alexforencich/verilog-axi/$rev/rtl/axil_ram.v" -o "$src.tmp"
    mv "$src.tmp" "$src"
fi
echo "5a5ae8c10ab01d8ab3ed18418f4dadfa9c7cadb584ab14838a8d18ac4c3b5644  $src" | sha256sum -c -
"$v" --binary --timing --trace -Wno-WIDTH -j 3 --Mdir "$dir/obj" --top-module bench benchmarks/axil_ram/bench.sv "$src" >"$dir/build.log"
for mode in raw clean early withdraw corrupt; do
    out=$dir/$mode
    mkdir -p "$out"
    (cd "$out" && ../obj/Vbench "+$mode" >sim.log)
    rc=0
    python3 -m streamscope axil "$out/bus.vcd" --clock bench.clk --reset-n bench.reset_n \
        --interface bench.s_axil --strict --require-drained --fail-on-error --json "$out/result.json" >"$out/check.log" || rc=$?
    if [ "$mode" = clean ]; then test "$rc" = 0; else test "$rc" = 1; fi
done
python3 - <<'PY'
import json
from pathlib import Path

for mode in ("raw", "clean", "early", "withdraw", "corrupt"):
    result = json.loads((Path("build/axil_ram")/mode/"result.json").read_text())
    tx = result["transactions"]
    if len(tx)!=64 or result["held"] or any(result["pending"].values()) or result["stats"]["errors"]:
        raise SystemExit(f"{mode} incomplete or errored transactions")
    for i in range(32):
        w,r = tx[2*i:2*i+2]
        word = 0xcafe0000+i
        expected = word ^ int(mode=="corrupt" and i==7)
        if (w["awaddr"],w["wdata"],r["araddr"],r["rdata"]) != (4*i,word,4*i,expected):
            raise SystemExit(f"{mode} wrong transaction pair {i}")
    expected = {
        "raw":[("early_response",t["channel"],t.get("aw_edge",t.get("ar_edge"))) for t in tx],
        "clean":[], "early":[("early_response","b",5)],
        "withdraw":[("withdrawn","r",tx[15]["response_edge"]-1)],
        "corrupt":[("changed","r",tx[15]["response_edge"])]
    }[mode]
    actual = [(e["kind"],e["channel"],e["edge"]) for e in result["events"]]
    lines = (Path("build/axil_ram")/mode/"sim.log").read_text().splitlines()
    observed = [(ch, int(edge)) for line in lines if line.startswith("TIMING ")
                for _, ch, edge in [line.split()]]
    timing = [e for e in result["events"] if e["kind"] == "early_response"]
    if observed != [(e["channel"], e["edge"]) for e in timing]:
        raise SystemExit(f"{mode} disagrees with independent simulator monitor")
    if any(e["reason"] != ("same_edge" if mode == "raw" else "no_prior_request") for e in timing):
        raise SystemExit(f"{mode} incorrect timing classification")
    if actual != expected:
        raise SystemExit(f"{mode} unexpected events {actual[:3]}")
    print("PASS", mode, len(tx), "transactions,", len(actual), "expected findings")
PY
