# StreamScope

**Find the first AXI4-Stream transfer that went wrong.**

[![Verification](https://github.com/arjavsolos/StreamScope/actions/workflows/streamscope-release.yml/badge.svg?branch=main)](https://github.com/arjavsolos/StreamScope/actions/workflows/streamscope-release.yml)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-24506a)
![Local analysis](https://img.shields.io/badge/analysis-local-08796c)

[Quick start](#quick-start) · [Waveform guide](WAVEFORMS.md) · [Regression tests](#verification) · [FPGA guide](fpga/README.md)

StreamScope turns simulation waveforms into searchable transactions. Follow a word through a pipeline, inspect the clock edges around a stall, or run the same checks in CI. The browser workspace runs on your computer. Your waveform stays local.

## Quick start

With **Python 3.10+** and Git installed, run the following in a terminal. On Windows you can use `py` in place of `python`.

```sh
git clone https://github.com/arjavsolos/StreamScope.git
cd StreamScope
python -m streamscope app
```

Choose **Try pipeline demo**. The demo includes its own waveform, so you can start without an FPGA, simulator, or additional Python packages.

### Why can every interface pass while the pipeline fails?

In the demo, every stage obeys the handshake rules. One byte changes between the buffer and the output. StreamScope reports **Path FAIL · Interfaces PASS** and selects the first mismatch.

| Beat 5 | Accepted at clock edge | TDATA |
|:---|---:|:---|
| Source | 6 | `0x12340005` |
| Buffer | 8 | `0x12340005` |
| Output | 10 | `0x12340105` |

Select **edge 8** and **edge 10** to inspect the sampled signals. Byte lane 1 changed from `0x00` to `0x01`. That narrows the search to the link between two probes. The waveform alone cannot identify the RTL statement responsible.

For a second example, choose **Try fault demo** to see a source change its payload while waiting for READY. Stop the local server with **Ctrl+C** in the terminal.

## Inspect your own design

Drop an uncompressed VCD up to 100 MiB into the workspace. If the capture has several clocks, select the clock and reset that belong to the interfaces you're inspecting.

| Question | Where to look |
|:---|:---|
| Did VALID drop or did a payload change during a stall? | **Diagnostics** shows the violation and nearby samples. |
| Which word was accepted, and how long did it wait? | **Transactions** lists accepted beats, packet boundaries and wait cycles. |
| Where did two copies of a stream diverge? | Add stages in source-to-sink order and choose **Compare path**. |
| Did a design change alter the data or timing? | Use `diff` on two captures and `compare` for report metrics and tracked paths. |

Use **Compare path** for ordered, equal-width stages on the same clock that preserve the stream. For repacking or intentional payload changes, see [byte-level tracking](WAVEFORMS.md#compare-two-sites-in-a-pipeline) and [packet transformations](WAVEFORMS.md#verify-packet-transformations).

**Save report** exports the active tab as standalone HTML. Review it before sharing because it can contain signal names and raw payloads.

<details>
<summary>Capture limits, setup options and other protocols</summary>

- The workspace shows the first 50,000 transaction rows and up to 30 diagnostic windows per interface. It uses temporary disk space and rescans the waveform when you compare stages.
- Run `python -m streamscope app --no-open` to print the local address without launching a browser. Closing the tab leaves the server running.
- For larger VCDs and gzip-compressed VCDs, use the CLI. Install optional FST support with `python -m pip install ".[fst]"`. To install just the CLI and workspace, run `python -m pip install .` from the repository root.
- For custom signal names, [map the pins explicitly](WAVEFORMS.md#custom-signal-names). Generic discovery uses only ready, valid and data.
- The CLI also includes `apb`, `axil` and `axi4` for APB3, AXI4-Lite and AXI4 memory transactions. See the [waveform guide](WAVEFORMS.md) for supported checks and assumptions.

</details>

## Run a regression

Try a complete passing example from the repository root. Use a fresh output directory or filenames you can replace.

```sh
python -m streamscope demo clean.vcd --clean
python -m streamscope list clean.vcd
python -m streamscope analyze clean.vcd --strict --require transfer --require-drained --html report.html
```

Open `report.html` to inspect five accepted transfers. Replace `clean.vcd` with your simulation dump to check your design. The `--require transfer` flag prevents an idle interface from satisfying a test that expects traffic.

| Verdict | Meaning | Exit with `--strict` |
|:---|:---|:---:|
| **PASS** | The requested checks completed without a detected problem. | 0 |
| **FAIL** | A violation or unmet requirement was observed. | 1 |
| **INCONCLUSIVE** | Missing or uncertain evidence prevented a complete check. | 1 |
| **ERROR** | The input or arguments could not be processed. | 2 |

For an offline walkthrough with both a clean and a faulty capture, run `python -m streamscope quickstart --open`. For automation, see [coverage and regression gates](WAVEFORMS.md#coverage-and-regression-gates).

## Verification

The [historical regression suite](benchmarks/history/README.md) runs the same stimulus against each upstream fix and its parent revision. The earlier RTL must produce the expected symptom. The corrected RTL must transfer the expected data and drain completely.

| Upstream design | What the tests reproduce |
|:---|:---|
| [PULP Common Cells FIFO](https://github.com/pulp-platform/common_cells/commit/c777d27e5aa585f6c53cc68fbbcae6a542d9b1c1) | Unexpected output from an empty FIFO and overwritten data in a full FIFO |
| [Verilog AXI Stream FIFO](https://github.com/alexforencich/verilog-axis/commit/e493c6cdb4fd20939b7b9a613e9ab6fd7395ada2) | VALID withdrawn during a pause, even though all words eventually arrive |
| [Verilog AXI Stream adapter](https://github.com/alexforencich/verilog-axis/commit/c1c3dc0b66e98a186878b32a4d65cdcd00eaa358) | Correct data words with no bytes marked valid after width conversion |

Run the software tests without hardware or an RTL simulator.

```sh
python -m unittest discover -s tests -p "test_wave*.py"
```

See [verification instructions](WAVEFORMS.md#reproduce-verification) for simulator dependencies and [GitHub Actions](https://github.com/arjavsolos/StreamScope/actions) for current results.

## FPGA monitor

The [passive RTL tap](rtl/axis_monitor.sv) observes AXI4-Stream traffic without driving the data path. An optional [AXI4-Lite wrapper](rtl/axis_monitor_axil.sv) lets a processor read frozen counters and triggered traces while traffic continues.

**Hardware status** · Simulation and synthesis estimates are available. Physical board validation and routed timing measurements are pending. See the [FPGA integration guide](fpga/README.md) for the register map, Vivado setup and Linux readout.

<details>
<summary>Hardware setup, simulation and dashboard</summary>

### Inspect a fault waveform

Open [dashboard/trace.html](dashboard/trace.html) locally for a simulated 256-clock capture. Jump to clock 260 and compare the stalled payload with the word accepted on the next edge. Run `bash check.sh` to regenerate `build/trace.json` from AXI-Lite reads. The [FPGA guide](fpga/README.md) covers Vivado tasks, IP packaging, a Zynq-7000 demo, Linux UIO readback and the register map. Vendor builds and physical board testing are pending.

### Try the dashboard

Open dashboard/index.html directly in a browser from your local checkout. Select results/snapshots.jsonl or your own complete JSONL recording. The viewer reads up to 100 recent samples from the final 64 KiB locally. Use the server mode below for automatic file updates.

From the repository root run `python3 dashboard/run.py` (Windows also supports `py dashboard/run.py`) or use the VS Code **StreamScope: View snapshots** task in Linux or WSL. Open http://127.0.0.1:8765 and step through the four simulated captures. Only Python 3.10+ and a modern browser are needed. Stop with Ctrl+C.

For a live local file, run `python3 dashboard/run.py --file path/to/capture.jsonl`. Have one producer append and flush a complete snapshot per line using sw/telemetry.h. The page polls once per second and displays up to 100 complete samples in the final 64 KiB. Select an earlier sample to pause and choose Follow latest to resume. The file must be on the server machine. The viewer does not communicate directly with an FPGA or send anything to external services. It listens only on loopback. Use it on a trusted machine.

The graph shows transfer, stall and idle fractions over each captured window. Avoid adding overlapping samples together. Run `python3 dashboard/test_viewer.py` to check input parsing.

### VS Code quick start

On Windows, open this repository in a **WSL Ubuntu** window in VS Code. On Linux, open the folder directly. Install the prerequisites in First run below. In Terminal > Run Task choose **StreamScope: Install simulator and synthesis tools** once. Then press **Ctrl+Shift+B** to run lint, the bus test, the four stream simulations, C driver integration test and wrapper synthesis. A terminal alternative is `bash check.sh` after setup. Expect sixteen PASS lines, including trace capture and Linux reader tests. See build/synthesis.log for the complete wrapper report. Yosys implements the snapshot array as registers.

Start with [the tap](rtl/axis_monitor.sv), then [the register interface](rtl/axis_monitor_axil.sv) and [its test](tests/tb_axil.sv).

</details>

<details>
<summary>Registers, baseline replay and hardware test procedure</summary>

### Processor interface

Use axis_monitor_axil with a shared clock and synchronous active-low reset. Connect local 8-bit byte offsets, 32-bit data, and independent AXI-Lite read and write channels. Decode the address region upstream. Protection attributes are ignored and not exposed. One write and one read can be outstanding. Wait for the write response before reading. A simultaneous read sees the previous snapshot.

| Offset | Access | Meaning |
|---|---|---|
| 0x00 | W, reads zero | Bit 0 captures, bit 1 clears live counters. Requires WSTRB[0]. |
| 0x04 | R | Bits 7–6 framing, bit 5 timeout, bit 4 snapshot valid, bit 3 saturation, bits 2–0 first fault |
| 0x08 | R | Cycles |
| 0x0C | R | Bytes |
| 0x10 | R | Accepted packet ends |
| 0x14 | R | Stalled cycles |
| 0x18 | R | Longest stall |
| 0x1C | R | First fault mask |
| 0x20 | R | First fault cycle |
| 0x24 | R | Accepted beats |
| 0x28 | R | Version 0x00000203 |
| 0x2C | RW | Stall limit in consecutive clock cycles, low 16 bits |
| 0x30 | RW | Expected packet length in accepted beats, low 16 bits |

Write 1 to offset 0 and wait for OKAY. Read status and the counters. Each value reflects state immediately before the command executes. Write 2 to clear live state only, or 3 to capture then clear. Clear skips the command edge and forgets pending transfers. Snapshot-only operation avoids that gap. Reset invalidates the snapshot. Unmapped, misaligned and read-only writes return SLVERR, as do invalid reads. The wrapper uses fixed 32-bit counters.

### Baseline replay

Open StreamScope.html locally to replay the included simulation. No software installation or network connection is needed for the replay. Start at cycle 6 and advance once. Data changes before acceptance. The example deliberately inserts faults. The replay is a fixed teaching example with embedded results, not a live simulator or CSV importer.

### First run

Use Linux or Ubuntu under WSL on Windows. Open a terminal in the repository root. The following commands assume Python 3.12, venv, make and a C++20 compiler. For a fresh Ubuntu 24.04 install use `sudo apt update && sudo apt install python3-venv build-essential` first.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
verilator-cli --lint-only -Wall rtl/axis_monitor.sv
python verify.py
yowasp-yosys -s synth.ys
```

The tools were exercised on x86-64 Linux. The script also accepts a native Verilator 5 installation on PATH. Each configuration should print PASS for 10,627 sampled edges. Compiler output and raw stimulus/results go under build/. Rerunning writes results/checks.txt and results/demo.csv. The HTML retains the shipped trace. Run synthesis separately and look for zero reported problems. The synthesis summary in results/ is from the original default build. Generic cells are not FPGA LUTs, timing estimates, or a claim of silicon area.

### What is in the hardware

The only design source needed is rtl/axis_monitor.sv. The tap listens to one stream and has no path driving READY or VALID. Extra fanout can still affect physical timing. Connect all signals in the same clock domain. Example for a 32-bit bus inside a parent module:

```systemverilog
wire [31:0] ticks, transfers, ends, octets, blocked, peak, first_at;
wire [2:0] flags;
wire clipped;
axis_monitor #(.BYTES(4), .WIDTH(32)) tap (
    .clk(aclk), .reset_n(aresetn), .clear(clear_window),
    .tvalid(s_tvalid), .tready(s_tready), .tdata(s_tdata),
    .tkeep(s_tkeep), .tlast(s_tlast),
    .cycles(ticks), .beats(transfers), .packets(ends), .bytes_seen(octets),
    .stalls(blocked), .longest_stall(peak), .first_fault(flags),
    .first_fault_cycle(first_at), .saturated(clipped)
);
```

Use a same-clock logic analyzer or capture the outputs together in user registers. Unused outputs may be optimized away. No software bus or clock crossing is included. BYTES is the positive number of byte lanes. WIDTH is the positive counter width in bits. Tie KEEP to all ones if every byte is meaningful. Tie LAST low on unframed streams and ignore packets. TSTRB, TUSER, TID and TDEST are outside this version.

### Reading results

- Drive reset_n low across a rising edge before use. Clear is synchronous, active high. Both erase all state and skip that edge. Avoid clearing during a pending transfer because the monitor forgets its history.
- cycles starts at 1 on the first active rising edge. beats increments when both TVALID and TREADY are high. packets counts accepted TLAST markers. bytes_seen sums asserted TKEEP lanes on accepted beats, including noncontiguous masks. These are observations even when the source is misbehaving.
- stalls counts valid cycles without ready. longest_stall includes the current consecutive run. Idle cycles break a run. A stall is legal.
- The first edge after a stall must still present the pending transfer, including on the accepting edge. first_fault is a sticky bit mask. 1 means VALID dropped, 2 means KEEP or LAST changed, 4 means a previously enabled byte changed. 6 means both changes. Withdrawal takes priority. No code means no monitored violation observed. first_fault_cycle records the edge of detection. Later faults leave it unchanged.
- Counters clamp at 2^WIDTH - 1. saturated becomes sticky on attempted overflow. Discard clipped rate measurements. At 125 MHz with four active bytes every cycle the 32-bit byte counter fills in about 8.59 seconds. Use 64-bit counters for longer runs and revalidate timing.
- For unclipped windows with cycles > 0, bytes per second = bytes_seen × clock frequency in Hz / cycles. Stall fraction over all time = stalls / cycles. Count comparisons alone cannot prove a packet disappeared or detect every corrupted value.

### Test method and next experiment

tests/tb.sv drives each sample before the rising edge. verify.py compares nine RTL outputs on every edge with an independent Python model. Cases include legal stalls, partial transfers, withdrawn VALID, changing data and control, clear, reset, long runs, saturation at narrow widths and seeded random traffic. No four-state X/Z analysis, unbounded proof, board measurements or full protocol certification.

Try replacing x(41) with x(40) in verify.py and rerun. In the 32-bit demo CSV the first fault should move to cycle 9 with code 2 because LAST changes. Restore the sample afterward. The next engineering target is a real FPGA timing and utilization report.

</details>

<details>
<summary>Resource estimates, interrupts, C driver and stream checks</summary>

### Xilinx 7-series resource estimate

After installing the tools, run **StreamScope: Estimate 7-series resources** in VS Code or `bash estimate.sh`. The task checks for a completed run and saves the full report in `build/xc7.log`.

For a side-by-side comparison use **StreamScope: Compare 7-series modules** or `bash estimate.sh all`. Pass an individual module name to run one. The default is axis_monitor_axil. The 0.2.3 estimates below use default parameters, Yosys 0.72, six-input ABC mapping and no clock or pad buffers.

| Module | LUT1–6 | Flip-flops | CARRY4 | RAM32M |
|---|---:|---:|---:|---:|
| Passive tap | 193 | 298 | 49 | 0 |
| Tap with processor interface and alarms | 386 | 662 | 66 | 0 |
| Paired comparator, depth 16 | 87 | 53 | 12 | 7 |
| Standalone self-test, reduced counter widths | 128 | 144 | 22 | 0 |

Each row is a separate design. RAM32M is distributed memory and consumes additional LUT resources beyond the logic LUT column. The default paired comparator stores up to 16 beats. These are pre-placement primitive counts. Actual utilization and clock speed require implementation on a specific part.

### Fault interrupt

The wrapper output `fault_irq` is active high. It asserts after the first monitored fault edge, even if software has never requested a snapshot. Connect it to a same-clock, level-sensitive interrupt input or leave it open. Counter saturation alone does not trigger it. Stalls raise the interrupt only at a configured limit.

To service an interrupt, write 3 to CONTROL and wait for the write response. This preserves the fault in the snapshot and clears live counters and the interrupt. Read STATUS and FIRST_FAULT_CYCLE before requesting another capture. A new fault can raise the line again during those reads. Recheck the line before returning. Snapshot alone does not acknowledge the interrupt. Clear alone discards the live evidence. The synchronous clear edge is excluded from measurement.

### C driver

Include [sw/streamscope.h](sw/streamscope.h) from C99 or C++. Supply platform-specific 32-bit register callbacks taking a context pointer and byte offset. The callbacks must use ordered device access, enable all write lanes and report success only after the transaction completes. Serialize access across threads and interrupt handlers. Verify the hardware version at offset 0x28 before use.

```c
#include "sw/streamscope.h"

bool service_fault(const ss_bus *bus, ss_sample *sample) {
    return ss_capture(bus, true, sample);
}
```

Use false instead of true to capture without clearing. Only consume the output when the call succeeds. If a register read fails after a successful capture command, retry with ss_read_snapshot(bus, sample) before any new capture. An uncertain write outcome means a snapshot may be stale. Confirm the command completed before relying on it.

Run `bash driver_test.sh` for the C99 syntax check and the C++ integration harness. It drives the Verilated wrapper through bus transactions, injects a stalled payload change, checks the interrupt and all reported metrics, then injects a failed final read and recovers the saved sample. The test uses simulated bus callbacks. No physical board or OS-specific driver is required.

### Stall watchdog

Set the low 16 bits at 0x2C or call `ss_set_stall_limit(&bus, 256)`. Zero disables the watchdog and is the reset default. Each effective configuration write starts a fresh countdown on the following clock. A run of N consecutive TVALID cycles without TREADY raises the shared interrupt on cycle N. An accepted beat or idle cycle breaks the run. This is a user-defined performance alarm. AXI permits prolonged backpressure.

Snapshot STATUS bit 5 and `ss_sample.timed_out` preserve this event independently of the protocol fault code. Reprogramming the limit does not acknowledge it. Clear live state to rearm while retaining the configured limit. Reset also disables the limit. Clear during a continuing stall restarts the countdown.

### Fixed-length packets

At a known packet boundary, program 0x30 with 1–65535 expected beats via `ss_set_packet_length(&bus, beats)`. Use zero for variable-length streams (default). The first accepted beat after programming or clear starts a packet. No beat is counted on the configuration execution edge for this length check. Idle clocks and stalls are ignored. A partial final beat counts once.

The first mismatch raises fault_irq. STATUS bits 7–6 and `ss_sample.frame_error` save 1 for an early TLAST or 2 for TLAST absent at the expected beat. Extra beats after a missed boundary are ignored until an accepted TLAST. Clearing restarts alignment, so pause at a packet boundary before clearing or reconfiguring. Reset disables the checker. Reprogramming alone does not clear a latched error. These flags are independent of the handshake fault timestamp. A truncated packet with no more transfers cannot be diagnosed until the expected beat arrives. This check assumes fixed-length, non-interleaved packets and cannot detect byte corruption.

### Compare two interfaces

[axis_pair](ip/axis_pair.sv) is a standalone tap for a transparent, in-order pipeline. Wire in_* before and out_* after the pipeline. Both sides must share a clock, reset, beat width, byte placement and packet boundaries. Use BYTES >= 1 and DEPTH >= 1. Choose DEPTH at least as large as the maximum number of beats in flight. The default is 16. This comparison is unsuitable for compression, width conversion, interleaving and clock crossings.

The monitor queues accepted inputs and compares accepted outputs against the oldest entry. An empty queue allows a same-edge transfer. A full queue allows a simultaneous removal and insertion. Data comparison ignores lanes disabled on either side. KEEP itself is compared exactly. A synchronous active-low reset or high clear erases the queue and evidence. Start only at a drained boundary.

| error | Interpretation |
|---|---|
| 0 | No observed mismatch |
| 1 | Different active bytes |
| 2 | Different KEEP or LAST |
| 3 | Both data and metadata differ |
| 4 | Accepted output without a corresponding input |
| 8 | Monitor capacity exhausted. Increase DEPTH and retest. |

On the first error the tap freezes the pre-error pending count and saturating 32-bit matched count. It never drives the data path. A backlog alone does not prove loss. Check pending after a known drain. Swapping identical transfers is unobservable. Inspect the outputs with a same-clock analyzer. This module has no AXI-Lite interface.

</details>

<details>
<summary>Telemetry, verification and FPGA self-test</summary>

### Snapshot export

Include [telemetry.h](sw/telemetry.h) on platforms with stdio. After a successful capture, call `ss_emit(stream, &sample)` and check its return value and `fflush(stream)`. Use a single writer. Each newline-terminated JSON object describes one snapshot. Flags use 0 or 1. The output contains counters and flags only. Use `bash driver_test.sh` to reproduce the four simulated samples in results/snapshots.jsonl. These independent examples exercise a changed payload, idle stream, watchdog expiry and early TLAST.

### Watch a running simulation

Use **StreamScope: Simulate live traffic** in VS Code or run `bash demo.sh` on Linux or WSL after tool setup. Open the printed address. To avoid a port conflict run `bash demo.sh --port 8789`. The viewer starts a real Verilated instance of the processor wrapper and follows build/live.jsonl. Stop the viewer with Ctrl+C.

The generator produces 60 independent measurement windows about 1.2 seconds apart, then leaves the results available for inspection. This is wall-clock pacing for the viewer. It does not represent FPGA clock frequency. Each window sends 128 four-byte beats with a nominal 16 beats per packet. A 12-window pattern repeats five times.

| Window | Injected event |
|---|---|
| 4 | Receiver blocks for ten cycles with an eight-cycle timeout |
| 7 | A pending word changes before acceptance |
| 10 | A packet ends one beat early |
| Others | Legal backpressure |

Each sample passes through RTL counters, simulated AXI-Lite reads, the C driver and the JSON exporter. The driver test runs the first 12 windows without presentation delays and checks each result before writing it.

### Bounded verification

Run `bash proof.sh` to compare the passive monitor with a symbolic reference in Yosys. This checks nine reported values across a 12-step, two-state, single-clock model. The first step requires reset. Thereafter data, strobes, reset, clear, ready and valid are unconstrained. The reference uses wider arithmetic and clips each result before comparing it to the DUT. Two byte lanes and three-bit counters make partial beats and overflow reachable within the bound. Results are in build/proof.log. The proof covers this reduced configuration only. It does not establish correctness for every parameter or arbitrary trace length.

### Processor-free FPGA self-test

Synthesize [stream_selftest](examples/stream_selftest.sv) with rtl/axis_monitor.sv. Provide a board wrapper with the actual clock, timing and pin constraints. Drive its inputs from synchronous logic or a virtual I/O core. Synchronize and debounce any external buttons. The example does not include a bitstream.

1. Assert reset_n low over at least one rising edge, then release.
2. Choose a 32-bit seed and mode. Pulse start for one clock while busy is low. Seed and mode are latched.
3. After six more clocks check done and passed. Both stay high after success until the next start or reset. A fault in an injection test is expected. Passing means the observed fault and counters matched the scenario.

| Mode | Scenario | detected | fault_cycle |
|---|---|---|---|
| 0 | Legal two-cycle stall | 0 | 0 |
| 1 | Withdraw VALID | 1 | 4 |
| 2 | Change LAST | 2 | 4 |
| 3 | Flip a data bit | 4 | 4 |

Run all four modes. If done is high and passed is low, record the mode and output values. This exercises the passive tap with internal stimuli only. It does not validate a customer pipeline, AXI-Lite bus, signal integrity or physical timing. The automated test repeats 256 simulations and checks reset during an active run.

### AXI-Lite stress test

The driver test also runs 50,000 deterministic randomized bus cycles against a reference model of the configuration registers. It varies byte strobes, channel arrival order and response stalls, inserts resets, checks invalid address responses and compares same-edge reads to the old value. The seed is fixed in tests/bus_stress.h for repeatability. The assertions target this wrapper's latency and one-outstanding policy.

### Export a standalone report

Run `python3 dashboard/export.py build/quick.jsonl StreamScope-Demo.html --simulated` after the driver test. Open the resulting HTML file in a browser. Select samples 4, 7 and 10 to inspect the injected events. Omit --simulated for a real capture. The exporter embeds the last 100 validated samples within the last 64 KiB. It rejects partial final lines and existing destinations. The file includes measured counters and fault flags, so review it before sharing.

</details>
