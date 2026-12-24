#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
v=$(command -v verilator || command -v verilator-cli)
dir=build/apb_cdc
rev=2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b
mkdir -p "$dir"
fetch() {
    local file="$dir/$1" digest="$2"
    if [ ! -f "$file" ]; then
        curl -fsSL "https://raw.githubusercontent.com/ZipCPU/wb2axip/$rev/rtl/$1" -o "$file.tmp"
        echo "$digest  $file.tmp" | sha256sum -c -
        mv "$file.tmp" "$file"
    fi
    echo "$digest  $file" | sha256sum -c -
}
fetch apbslave.v 65d2db9fda0f5f5cb40fddac161927d67869d18d56be5b1a3a9f0694a41994c0
fetch apbxclk.v 3bf468568f6df0fb735c5ee9d343f71c78bca3ddab84fb1ec7aa13897d90075f
"$v" --binary --timing --trace -j 3 --Mdir "$dir/obj" --top-module bench \
    benchmarks/apb_cdc/bench.sv "$dir/apbxclk.v" "$dir/apbslave.v" >"$dir/build.log"
for mode in fast slow; do
    out="$dir/$mode"
    mkdir -p "$out"
    (cd "$out" && ../obj/Vbench "+$mode")
    for side in s m; do
        python3 -m streamscope apb "$out/bus.vcd" --interface "bench.$side" \
            --clock "bench.${side}_pclk" --reset-n "bench.${side}_presetn" \
            --strict --require-drained --fail-on-error --limit 128 --json "$out/$side.json"
    done
done
python3 benchmarks/apb_cdc/check.py "$dir"
