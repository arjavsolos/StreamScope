# Ethernet frame check sequence insertion

Run `bash benchmarks/ethernet/run.sh` from the repository root with the normal Verilator environment, curl and sha256sum. The script downloads and verifies [axis_eth_fcs_insert and lfsr](https://github.com/alexforencich/verilog-ethernet/tree/77320a9471d19c7dd383914bc049e02d9f4f1ffb/rtl). This is a second repository by the same upstream author as verilog-axis. It uses our own stimulus. The run suppresses width and incomplete-case warnings in this configuration. It does not establish lint cleanliness.

The bench sends one deterministic byte sequence at every length from 14 through 80, with periodic output backpressure. These are test frame bodies, without a preamble or input FCS. StreamScope checks both interfaces for hold violations and stall release. The benchmark independently captures accepted output bytes and compares them against the generated input padded to at least 60 bytes and followed by four little-endian CRC-32 bytes from Python zlib.

Expect 67 packets on each interface. The 3,149 input bytes become 4,498 output bytes after 1,081 padding bytes and 268 checksum bytes. Direct one-to-one tracking would give a false mismatch here. Open build/eth/report.html for stream metrics. The separate scoreboard prints the CRC verdict to the terminal.

The runner also uses StreamScope's ethernet transformation on the waveform. The original Python scoreboard remains a second check. Three negative controls replay copies of the first captured frame through the tracker, flipping a single bit in the payload, padding or FCS. These changes are local to the replay and leave the original waveform untouched.
