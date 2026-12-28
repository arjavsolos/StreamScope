# Historical stream regressions

Run `bash benchmarks/history/run.sh` from the repository root on Linux with
Python 3.10+, curl, sha256sum, a C++ toolchain and Verilator 5.054.
The release check runs this suite on pushes to main and pull requests.
The first run downloads only the listed RTL and headers. Each cached input
is checked against sources.lock. Delete build/history to rebuild from scratch.
VCD and JSON files stay under build/history. Open a VCD in the workspace
with clock bench.clk and active-high reset bench.rst. For the equal-width FIFO tests compare bench.s_axis
to bench.m_axis. These ports expose data, valid and ready only.
For the 8-to-16-bit adapter use the CLI byte tracker instead.
Run `python3 benchmarks/history/check.py` to repeat the CLI checks on saved traces.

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
| [verilog-axis adapter](https://github.com/alexforencich/verilog-axis/commit/c1c3dc0b66e98a186878b32a4d65cdcd00eaa358) | Tie the disabled input KEEP pin low while packing eight bytes | All four output words have zero valid bytes, packet ends at byte offset zero |

A historical failure must exit 1 with the expected evidence. Each corrected
run must exit 0, match all eight input bytes and drain completely. The bench
independently checks the corrected output against the stimulus sequence.

### Cross-revision checks

For each scenario the release gate also runs `streamscope diff` on the sink.
The corrected trace compared with itself must pass. Comparing the corrected
baseline with the parent must fail with the expected evidence. The empty
FIFO diverges at edge 6 without a protocol finding. The full FIFO changes
bit 2 at edge 10 alongside a payload violation. The pause case withdraws
VALID without changing any accepted word. The adapter first differs at
edge 7 in the sink comparison, before the byte tracker reports the packet
length error at edge 13. No payload bits can be compared across disjoint
byte enables.

Run the synthetic controls without an RTL simulator from the repository root.

```sh
python -m unittest discover -s tests -p 'test_wave_mutations.py'
```

These cases vary the location of a bit flip, loss or duplication in a
sequence with repeated words and backpressure. They check the earliest
observable difference. The exact position of a loss inside a run of
identical words may be unknowable. Changes confined to disabled lanes
must pass.
