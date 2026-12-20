#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [ -d .venv ]; then source .venv/bin/activate; fi
mkdir -p build
estimate() {
    local top=$1 src log script
    case "$top" in
        axis_monitor_axil) src="rtl/axis_monitor.sv rtl/axis_monitor_axil.sv"; log=build/xc7.log ;;
        axis_monitor) src="rtl/axis_monitor.sv"; log=build/xc7-tap.log ;;
        axis_trace) src="rtl/axis_monitor.sv trace/*.sv"; log=build/ring-map.log ;;
        axis_pair) src="ip/axis_pair.sv"; log=build/xc7-pair.log ;;
        stream_selftest) src="rtl/axis_monitor.sv examples/stream_selftest.sv"; log=build/xc7-selftest.log ;;
        *) echo "Expected axis_monitor_axil, axis_monitor, axis_pair, axis_trace, stream_selftest or all" >&2; exit 2 ;;
    esac
    script="build/$top.ys"
    sed -e "1c read_verilog -sv $src" -e "s/-top axis_monitor_axil /-top $top /" synth_xc7.ys >"$script"
    if ! yowasp-yosys -s "$script" >"$log" 2>&1 || ! grep -qx XC7_COMPLETE "$log"; then
        tail -20 "$log" >&2
        echo "Incomplete synthesis. See $log" >&2
        exit 1
    fi
    awk -v top="$top" '
        /^=== / {lut=ff=carry=ram=0; name=$2}
        $2 ~ /^LUT[1-6]$/ {lut+=$1}
        $2 ~ /^FD/ {ff+=$1}
        $2=="CARRY4" {carry+=$1}
        $2 ~ /^RAM/ {ram+=$1}
        END {
            if (name!=top || !lut || !ff) exit 1
            printf "%-20s %8d %8d %8d %8d\n",top,lut,ff,carry,ram
        }
    ' "$log"
}
printf "%-20s %8s %8s %8s %8s\n" Module LUT FF CARRY4 RAM
if [ "${1:-}" = all ]; then
    for top in axis_monitor axis_monitor_axil axis_pair axis_trace stream_selftest; do estimate "$top"; done
else
    estimate "${1:-axis_monitor_axil}"
fi
