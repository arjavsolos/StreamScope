#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
v=$(command -v verilator || command -v verilator-cli)
root=build/history
while read -r hash variant url; do
    path=$root/$variant/$(cut -d/ -f4- <<<"$url")
    if [[ ! -f $path ]]; then
        mkdir -p "$(dirname "$path")"
        curl --retry 3 -fsSL "https://raw.githubusercontent.com/$url" -o "$path.tmp"
        echo "$hash  $path.tmp" | sha256sum -c -
        mv "$path.tmp" "$path"
    fi
    echo "$hash  $path" | sha256sum -c -
done < benchmarks/history/sources.lock

for project in adapter pulp axis; do
    for version in before after; do
        dir=$root/$project-$version
        bench=benchmarks/history/bench.sv
        if [[ $project == pulp ]]; then
            args=(-Wno-WIDTHEXPAND -DPULP -DCOMMON_CELLS_ASSERTS_OFF -I"$dir/include" "$dir/src/cc_passthrough_stream_fifo.sv")
            cases=(empty full)
        elif [[ $project == adapter ]]; then
            bench=benchmarks/history/adapter.sv
            args=(-Wno-WIDTHEXPAND "$dir/rtl/axis_adapter.v")
            cases=(keep)
        else
            args=(-Wno-WIDTHTRUNC "$dir/rtl/axis_fifo.v")
            cases=(pause)
        fi
        "$v" --binary --trace --timing -j 3 --top-module bench --Mdir "$dir/obj" \
            "$bench" "${args[@]}" >"$dir/build.log"
        for scenario in "${cases[@]}"; do
            (cd "$dir" && obj/Vbench "+$version" "+$scenario" && mv trace.vcd "$scenario.vcd")
        done
    done
done
python3 benchmarks/history/check.py
