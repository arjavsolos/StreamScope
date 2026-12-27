# Historical FIFO regressions

Run `bash benchmarks/history/run.sh` from the repository root on Linux with
Python 3.10+, curl, sha256sum, a C++ toolchain and Verilator 5.054.
The release check runs this suite on pushes to main and pull requests.
The first run downloads only the listed RTL and headers. Each cached input
is checked against sources.lock. Delete build/history to rebuild from scratch.
VCD and JSON files stay under build/history. Open a VCD in the workspace
with clock bench.clk and active-high reset bench.rst. Compare bench.s_axis
to bench.m_axis. These ports expose data, valid and ready only.

The same bench drives each upstream fix and its first parent. No local
edits to upstream logic are required. PULP assertions are disabled so
attempts to read an empty FIFO or write a full FIFO can reach the pins.
The test checks the observed symptoms under ready/valid semantics.
It does not generalize to every configuration of these cores.

| Fix | Stimulus | Required evidence on parent |
| --- | --- | --- |
| [PULP common_cells](https://github.com/pulp-platform/common_cells/commit/c777d27e5aa585f6c53cc68fbbcae6a542d9b1c1) | READY before input | Unexpected output at edge 6 despite clean interface checks |
| Same fix | Fifth offer held against full four-entry FIFO | Payload instability and 0x45 instead of 0x41 at edge 10 |
| [verilog-axis](https://github.com/alexforencich/verilog-axis/commit/e493c6cdb4fd20939b7b9a613e9ab6fd7395ada2) | Frame pause while first word stalled | One withdrawn VALID even though eight words match |

A historical failure must exit 1 with the expected evidence. Each corrected
run must exit 0, match all eight beats and drain completely. The bench
independently checks the corrected output against the stimulus sequence.
