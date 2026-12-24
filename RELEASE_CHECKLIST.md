# Release checks for waveform analysis

Run from the repository root on a clean checkout. Record the commit,
Python and simulator versions, platform, commands, and skipped checks.
Keep generated traces in build/. The external runs need Verilator and
network access on the first run, or cached sources matching the scripts.

Run `bash release_check.sh` in a disposable checkout on Linux. The script
builds the package, exercises its installed CLI, compares FST and VCD
fault windows, tests generated assertions, runs six external simulation suites,
compares RTL and Python fault masks and runs the hardware suite. It stops
on the first unexpected exit. It regenerates local simulation results.
Install Icarus Verilog (iverilog and vvp), a C/C++ toolchain, make, zlib and LZ4 development headers. See
`.github/workflows/streamscope-release.yml` for pinned simulator, synthesis
and waveform reader versions. The workflow runs on pull requests and pushes
to main. Confirm required status checks separately in branch settings.

For targeted reruns and performance measurements use the commands below.

```bash
set -e
python3 -m unittest discover -s tests -p 'test_wave*.py'
bash benchmarks/register/run.sh
bash benchmarks/gpio/run.sh
bash benchmarks/apb_cdc/run.sh
python3 -m benchmarks.parity.check
bash benchmarks/zipcpu/run.sh
bash benchmarks/axil_ram/run.sh
bash benchmarks/axi_ram/run.sh
python3 -m streamscope.scale --mb 100
python3 -m streamscope.scale --mb 1000 --fabric
```

## Stream tap simulator comparison

Run `python3 -m benchmarks.parity.check` from the repository root.
Both simulators run identical seeded inputs through the 32-bit tap.
The first 2,048 three-edge trials isolate individual stalled offers.
Another 64 sequences of 65 edges exercise repeated stalls, sticky faults
and resets. A Python model computes all nine RTL outputs at every edge.
StreamScope then reads each simulator's own VCD and must reproduce the
expected event kinds, edge positions and aggregate counters.

An additional eight-edge Icarus recording checks four-state decoding.
The analyzer must ignore unknown disabled lanes, mark active X and Z
data as unknown and detect a post-reset payload change. This last check
covers the waveform analyzer. The synthesizable monitor has no X/Z detector.
The short trials do not reach 32-bit saturation. Keep the reduced-width
counter tests in `check.sh` for overflow coverage.

## Minimum evidence for each candidate

| Area | Acceptance criterion | Remaining scope |
| --- | --- | --- |
| AXI4-Stream | All 1,024 qualifier and handshake combinations agree with the byte table. Verilator and Icarus each match the independent reference over 10,304 edges. Icarus checks active and masked X/Z values. Register run matches 512 beats, 64 packets and 1,920 bytes with zero pending. ZipCPU detects the expected latency violation. | Exercise additional bus widths and longer four-state traces. |
| AXI4-Lite | All five RAM scenarios pass their expected checks. Seed 1701 matches every changed field and edge across 128 read responses. | Review all five channel dependencies against Arm IHI 0022. |
| AXI4 | Seed 1703 matches checked and skipped byte counts and exact mismatches for 256 single-beat writes and reads. Seeds 1704 and 1705 verify 520 bursts across clean and corrupted runs, including the source write for 32 injected byte faults. Seed 1706 checks interleaved reads, reordered write responses and 16 outstanding bursts per direction in synthetic VCDs. 64-bit VCD tests cover narrow and unaligned INCR bursts, stalled X/Z lanes and partial strobes. Seed 1707 checks all four start lanes on the external 32-bit RAM with 104 bursts and 24 active-byte faults. Paired RAM runs verify two concurrent reads and two concurrent writes with shared and distinct IDs. Two external RAM banks with testbench-controlled ordering exercise interleaved reads and reversed B responses. RAM replay preserves the injected fault. | Exercise native reordering in a third-party interconnect. |
| APB3 | Seed 1702 matches address, direction, data and waits for 64 single-select transactions. ZipCPU apbxclk generates native waits for 256 transfers checked in both clock domains. | Verify 32 GPIO writes and reads against PULP apb_gpio. A simulated wrapper also checks 256 back-to-back transfers with 0–15 wait cycles and 128 injected errors under both CLI policies. Audit wait-state transitions against Arm IHI 0024. |
| Replay | A substituted response change, edited trace and malformed case cannot pass. Interrupted extraction leaves no published partial case. | Run disk-full and permission-denied tests on supported platforms. |

## Scale and architecture

On Linux with Python 3.12.16 a single development run took 8.532 s for
100 MB dense and 1.810 s for 1 GB fabric, each reporting 11 MiB peak
process memory. Fabric skips most signals. These samples predate the
qualifier check. For release, run each workload three times on the same
runner for the candidate and previous release. Require correct fault
edges and counts every time. Investigate median runtime or peak memory
increases above 20 percent before signing off.

The stream monitor bounds retained findings and context. AXI4 readback
keeps per-address byte history, so memory can grow with the written
address range even with a small outstanding queue. The scale runs above
do not measure this path. Before enabling it by default, benchmark
sparse writes over increasing address ranges and measure process memory
at the configured distinct-byte limit. Never silently discard evidence.

## Linux reader checks

The reader requires a register image of at least 4096 bytes or a UIO
device with aligned map 0 of at least that size. Verify size and offset
attributes are accessible under /sys/dev/char on the target. Use arm before
manual. A frozen or already triggered capture must be read or rearmed.
The reader expects exclusive control. File-backed tests exercise stale and
short images. Real device removal, bus errors and register timing still
require a board.

## Release blockers

- Run the entire matrix on a clean install and verify required CI jobs.
- Exercise a peripheral that stalls internally. The APB bridge supplies native waits, while its downstream memory responds immediately. The two-simulator gate covers the stream tap only.
- For hardware releases, also run bash check.sh, publish routed utilization
  and timing, and compare captured transfers with a known stimulus on
  two vendor families. Simulation alone cannot establish board behavior.
