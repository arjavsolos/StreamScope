# A historical AXI adapter failure

Run `bash benchmarks/history/run.sh` from the repository root with the Verilator environment, curl and sha256sum. This downloads and verifies two unmodified versions of Alex Forencich's axis_adapter. Compare build/history/before/report.html with build/history/after/report.html.

The [upstream fix](https://github.com/alexforencich/verilog-axis/commit/c1c3dc0b66e98a186878b32a4d65cdcd00eaa358) changes how the adapter handles a disabled input KEEP. The [parent](https://github.com/alexforencich/verilog-axis/blob/10b6d2f5bc50f965d6aee213415b60f1f9af58e5/rtl/axis_adapter.v) incorrectly consumed that pin in the tested configurations.

The local stimulus sends bytes 1 through 32 as four eight-byte packets per path, with periodic backpressure. The input has KEEP disabled, so every accepted byte counts. The physical unused input is tied low. The output has KEEP enabled. There is no injected output corruption.

| Path | Output beats in both runs | Parent valid bytes | Fixed valid bytes |
|---|---:|---:|---:|
| 8-bit bypass | 32 | 0 | 32 |
| 8-to-32-bit adapter | 8 | 0 | 32 |

Both revisions preserve packet counts and show no hold violations. The equal-width tracker finds the first bypass mismatch at rising edge 4. The old output marks the byte absent. StreamScope displays disabled bytes as zero, which says nothing about the raw data wire. The byte tracker detects the early packet end at edge 12 on the 8-to-32 path. The first expected byte was accepted at edge 4. The fixed converter matches all 32 bytes and four packet ends. This reproduces one historical defect under two configurations.

## FIFO pause during a stalled offer

Run `bash benchmarks/history/pause.sh` with the same prerequisites. This tests the synchronous FIFO from [the parent](https://github.com/alexforencich/verilog-axis/blob/7823b916bfd298441d5fdabf0b03d0ae8dc210e8/rtl/axis_fifo.v) and [the pause fix](https://github.com/alexforencich/verilog-axis/commit/e493c6cdb4fd20939b7b9a613e9ab6fd7395ada2). Both unmodified revisions see two four-word frames. The local testbench requests a frame-aware pause at edge 11 while the receiver is blocking the first word.

The old FIFO acknowledges at edge 12 and withdraws VALID. The corrected FIFO holds its offer, delivers the first frame on edges 16 through 19 and acknowledges at edge 20. The accepted data scoreboard passes on both runs. Strict protocol checking must fail only on the parent. Compare build/pause/before/report.html and build/pause/after/report.html. This experiment covers one synchronous configuration and does not test the asynchronous FIFO.

## Combined pipeline regression

Run `bash benchmarks/history/pipeline.sh` to simulate both revision pairs
and verify the exit codes and JSON from `pipeline --strict`. The adapter
bypass diverges at edge 4 on KEEP. The FIFO matches eight transfers even
on the broken revision, so its withdrawal must independently fail the gate.
Both corrected revisions must pass. Each waveform gets a neighboring
`.vcd.pipeline.json` file. The existing byte tracker covers width conversion.
