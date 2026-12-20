# A historical AXI adapter failure

Run `bash benchmarks/history/run.sh` from the repository root with the Verilator environment, curl and sha256sum. This downloads and verifies two unmodified versions of Alex Forencich's axis_adapter. Compare build/history/before/report.html with build/history/after/report.html.

The [upstream fix](https://github.com/alexforencich/verilog-axis/commit/c1c3dc0b66e98a186878b32a4d65cdcd00eaa358) changes how the adapter handles a disabled input KEEP. The [parent](https://github.com/alexforencich/verilog-axis/blob/10b6d2f5bc50f965d6aee213415b60f1f9af58e5/rtl/axis_adapter.v) incorrectly consumed that pin in the tested configurations.

The local stimulus sends bytes 1 through 32 as four eight-byte packets per path, with periodic backpressure. The input has KEEP disabled, so every accepted byte counts. The physical unused input is tied low. The output has KEEP enabled. There is no injected output corruption.

| Path | Output beats in both runs | Parent valid bytes | Fixed valid bytes |
|---|---:|---:|---:|
| 8-bit bypass | 32 | 0 | 32 |
| 8-to-32-bit adapter | 8 | 0 | 32 |

Both revisions preserve packet counts and show no hold violations. The equal-width tracker finds the first bypass mismatch at rising edge 4. The old output marks the byte absent. StreamScope displays disabled bytes as zero, which says nothing about the raw data wire. The width-changing case uses the benchmark's explicit valid-byte expectation. The standard beat tracker cannot compare those unequal widths. This reproduces one historical defect under two configurations.
