# External AXI stream benchmark

From the repository root run `bash benchmarks/axis/run.sh` with the normal Verilator environment, curl and sha256sum. The first run downloads three checksum-pinned RTL files from [verilog-axis](https://github.com/alexforencich/verilog-axis/tree/48ff7a7e2ef782cf778d47910cf85835c64b1bce/rtl). Subsequent runs use the verified cache. Generated waveforms and reports stay under build/upstream.

The local testbench drives 128 packets through a three-stage register pipeline and FIFO under periodic backpressure. A separate scoreboard checks the raw output. In the second simulation the testbench flips the low bit of the 512th word on the observed output only. This is an injected fault outside the upstream design. Both runs should have zero hold violations. Compare clean.html with inject.html. The second path should first disagree at edge 952, with 511 expected and 510 seen. Pending entries at that point reflect the queue when matching stopped. They do not indicate lost data.

## Independent cocotb stimulus

Run the upstream [axis_register tests](https://github.com/alexforencich/verilog-axis/blob/48ff7a7e2ef782cf778d47910cf85835c64b1bce/tb/axis_register/test_axis_register.py) on the 32-bit skid-buffer configuration. This runs third-party Python code. Use an isolated development environment with Python 3.12, make and a C++20 toolchain.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install verilator==5.54.0 cocotb==1.9.2 cocotbext-axi==0.1.24 cocotb-test==0.3.0 pytest==9.2.0 cocotb-bus==0.3.0
bash benchmarks/axis/cocotb.sh
```

The runner verifies both downloaded files against pinned hashes and uses the upstream cocotb tests with seed 413. Each of four size sweeps sends 81 packets. One TUSER case and four 128-packet stress tests bring the total to 837. Inspect build/coco/results.xml for upstream results and build/coco/report.html for the independent comparison. The duplicated top-level signals are excluded. This tests one of nine upstream width and register configurations. No extra fault is injected.

## Ten-module simulation

Run `bash benchmarks/axis/suite.sh` with the Verilator environment described above. The first run downloads checksum-pinned sources from the same upstream revision. Open build/suite/report.html or inspect build/suite/report.json. These are ten modules in one repository, including the register, pipeline register and FIFO used earlier.

The local testbench sends 64 packets of 30 bytes per module with a repeating ready pattern. It checks each enabled output byte and packet boundary. StreamScope checks both sides for stability, stalls and counts, and compares the eight equal-width paths beat by beat. For the 32-to-64 adapter and 32-to-16 FIFO adapter the testbench checks byte ordering while StreamScope verifies aggregate counts. Frame adjusters use in-range packets only. This run exercises clean behavior under backpressure with a local stimulus, separate from the upstream cocotb test.

Explicit interface selection excludes internal metadata buses, including a non-byte-aligned header FIFO. Verilator warnings are nonfatal for this simulation. Upstream warnings include range, latch, multiple-driver, incomplete-case and combinational-loop diagnostics. This is a simulation check for these configurations only.
