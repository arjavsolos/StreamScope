# StreamScope trace bring-up

## See the failure first

Open [the waveform viewer](../dashboard/trace.html) locally in your browser. Its built-in example is a simulated AXI-Lite readback. At clock 259 the source offers 192 while READY is low. At 260 the receiver accepts 193. Byte 0 changed. Use the arrows to check that 193 transfers again on 261. The source injected a bad word on purpose.

Run `bash check.sh` from the repository root after the main README setup. The test writes `build/trace.json`. Choose **Open trace JSON** to view it. The snapshot viewer also links to the waveform page. Each page uses its own file format. The optional test `python tests/test_trace_ui.py` requires Playwright with Chromium installed, or CHROMIUM set to the browser executable.

## Build in Vivado

The Tcl files are development templates. Simulation, Yosys mapping and Tcl stub tests have run. Vivado, a board boot, Linux device configuration and hardware capture remain unverified. Run the following in a terminal with Vivado on PATH, from a disposable checkout or build directory tree under the repo. Scripts recreate their own projects under build. Keep hand edits elsewhere.

```sh
vivado -mode batch -source fpga/project.tcl -tclargs xc7z010clg400-1 selftest
vivado -mode batch -source fpga/project.tcl -tclargs xc7z010clg400-1 trace
vivado -mode batch -source fpga/package.tcl
```

The first two flows target 8 ns out of context. Replace the example part with your actual part. Review routing.rpt, utilization.rpt, timing.rpt and routed.dcp under build/vivado/PART/TOP. Inspect clock coverage, unconstrained paths, WNS and WHS. Top-level I/O timing requires your system constraints. The third command builds a local IP catalog under build/ip_repo. The VS Code tasks use a terminal where Vivado is installed. Run Windows Vivado in a native Windows terminal if WSL has only the simulation tools.

To exercise the processor path use a matching installed Zynq-7000 board preset. In Vivado Tcl run `get_board_parts` and copy the exact VLNV. Replace BOARD below. A bare chip part cannot specify a board's memory and peripherals. If your Red Pitaya revision lacks a preset, use its existing working board project and the manual connections below.

```sh
vivado -mode batch -source fpga/zynq.tcl -tclargs BOARD design
vivado -mode batch -source fpga/zynq.tcl -tclargs BOARD bitstream
```

The design script builds a new project with PS GP0, SmartConnect, synchronized reset and the demo IP. Inspect the preset, DDR, clocks, reset polarity and address in the generated block design. The bitstream command recreates the design and requests implementation and XSA export. It does not program a device. If edits were needed in the first project, apply them to the script or implement the edited design in Vivado. Review timing and DRC before using the board's normal boot flow. The design requests 125 MHz. Verify the realized frequency.

## Integrate in an existing project

1. Add build/ip_repo to the IP repositories, refresh and add StreamScope AXI Stream Trace.
2. Set DEMO=0 for passive operation. Fan out TVALID, TREADY, TLAST, TKEEP and TDATA to the five probe inputs. Use 32-bit data with no TSTRB. Tie unused LAST low and absent KEEP to 0xf. All signals and the AXI-Lite interface must share clk. Use reset_n synchronous to that clock. Do not connect unrelated domains directly.
3. Connect the AXI-Lite slave to a processor master via SmartConnect. Allocate an unused page-aligned 4 KiB address range. Optionally observe frozen. In DEMO=1 tie probe inputs low. The internal source, FIFO and throttled sink then drive the monitor.
4. Validate and implement. Compare timing and resource use with and without the probe. The standalone trace estimate from Yosys is 137 LUTs, 179 flip-flops, 18 CARRY4 and one RAMB36E1. This excludes the bus and demo. Check your own routed results.

## Read from Linux

The isolated design requests 0x43c00000. Confirm the actual address and map only that 4 KiB page through your board's Linux UIO setup. A typical node under a PL bus with one address and one size cell is below. Adjust it for the actual parent bus and kernel. Use a polling-capable UIO driver. Check map0 addr, size and offset in sysfs before opening the device. The reader requires offset zero, little-endian 32-bit MMIO and exclusive access.

```dts
trace@43c00000 {
    compatible = "generic-uio";
    reg = <0x43c00000 0x1000>;
};
```

Compile on the target and replace N with the verified device number.

```sh
cc -std=c11 -O2 sw/read_trace.c -o read_trace
./read_trace /dev/uioN demo > capture.json
```

The demo arms mode 3 and waits about two seconds at most. Expect 256 samples, cause 4, cycle 260 and post 32. Transfer the file to the laptop and open it in the trace viewer. For passive operation use `arm`, reproduce the issue and use `read > capture.json`. For a clean stream use `manual > capture.json` after arming to force a capture. Read retries do not rearm. Rearming discards the previous window. Files contain raw payloads, including disabled lanes and idle samples. Review before sharing.

## Register map

| Byte offset | Read | Write |
|---|---|---|
| 0x000 | ID 0x53535431 | Bit 0 arm, bit 1 manual, bits 3–2 demo mode. Arm wins |
| 0x004 | Frozen bit 0, cause bits 3–1, demo bit 4, valid count bits 16–8 | Reserved |
| 0x008 | One-based trigger cycle, saturates at 0xffffffff | Reserved |
| 0x00c | Post-trigger sample count | Reserved |
| 0x800 + 8i | Data word at chronological index i | Reserved |
| 0x804 + 8i | KEEP bits 3–0, LAST bit 4, READY bit 5, VALID bit 6 | Reserved |

Mode 0 is clean, 1 withdraws VALID, 2 flips LAST and 3 changes data. Trigger causes are manual 0, withdrawn VALID 1, LAST/KEEP 2, enabled data 4 and combined 6. Stream faults take priority over simultaneous manual requests. This recorder triggers on hold violations. Packet-length errors and watchdog events in the separate counter IP are outside this trigger set.

Read only while frozen and i below count. Unmapped or unavailable reads return SLVERR. The trigger index is count minus post minus one. The default full window has 223 prior samples, the trigger and 32 later samples. The bare axis_trace parameters allow AW from 1 to 16 and POST from 0 through 2^AW minus 1 with depth 2^AW. The packaged AXI map is fixed at AW 8 and POST 32.

## Verification boundary

Run `tclsh fpga/test.tcl` and `tclsh fpga/test_wiring.tcl` for file, constraint and stub wiring checks. These do not validate vendor command support. A hardware result needs board revision, Vivado version, part, achieved clock, WNS, WHS, resource report and captured JSON. Keep confidential files outside Git.
