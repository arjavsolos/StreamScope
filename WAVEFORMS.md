# Debugging a simulation with StreamScope 0.3

## Get started

Use Python 3.10+ from the repository root. Either run `python -m streamscope` directly or install into a virtual environment with `python -m pip install .` to use the `streamscope` command below. The built-in reader handles digital VCD and gzip-compressed VCD (.gz) with the Python standard library. No FPGA, browser server, tool license or API key is required for analysis.

### Optional FST input

Install the reader in the same environment as the CLI from the repository root.

```sh
python -m pip install '.[fst]'
streamscope list simulation.fst
streamscope analyze simulation.fst --auto-detect
```

The .fst extension selects pywellen. The same reader serves APB checks and assertion generation. It loads selected digital signals and merges their changes in timestamp order. Memory use depends on the selected histories. Both formats sample just before the rising edge. The tested environment uses Linux and Python 3.12.

To generate paired test recordings with Verilator, install the LZ4 and zlib development headers (liblz4-dev and zlib1g-dev on Ubuntu). Run `CHECK_FST=1 bash tests/check_wave.sh --rtl` for the fault replay and `bash tests/check_fst.sh` for the Ethernet simulation. The latter downloads pinned upstream RTL on first use. Both compare complete JSON reports. The Ethernet test also compares generated assertions.

```sh
streamscope demo broken.vcd
streamscope demo clean.vcd --clean
streamscope list broken.vcd
streamscope analyze clean.vcd --strict --json baseline.json --html clean.html
streamscope analyze broken.vcd --json current.json --html current.html
streamscope compare baseline.json current.json
```

The final command should return 1 because new findings are expected. In current.html select the first event. The source offers 40 while stalled and changes to 41 at acceptance. The second event is a change to LAST. Only reset-free cycles contribute to utilization. For automatic CI use `--strict` on the analysis command. Success returns 0, a failed gate returns 1 and input or argument errors return 2. Output HTML and JSON files replace existing files at those locations. Keep them private since they contain sampled data. Demo and assertion generation require new output files.

VS Code provides tasks for discovery, analyzing the active VCD, APB checks, tests and a small benchmark. For very large captures run the CLI directly without opening the file in the editor.

For an optional desktop and mobile smoke test with Playwright and Chromium installed, run `PYTHONPATH=. python tests/workspace_browser.py` from the repository root. Set `CHROMIUM` to use a specific browser executable.

## Review stream findings

Run `python -m streamscope app` and choose **Try fault demo**. Diagnostics
opens the earliest saved failure across all interfaces. **Previous** and
**Next** follow failures in edge order, then unknown samples. They switch
interfaces and clear the event type filter. The list covers saved events
only. Check the selected interface's count for omitted findings.

Each saved stream event includes a `diagnosis` with `category`, `evidence`,
`rule` and `check`. The existing `hint` combines the explanation for CLI users.
For a stalled offer, the report identifies the first stalled edge and
whether the changed beat transferred. Suggestions under **Where to look in
RTL** are investigation steps. A waveform cannot establish the responsible
line of RTL. Stall and packet limits are configured checks, and unknown
samples indicate incomplete evidence. These labels leave verdicts unchanged.

Choose **Waveforms** to inspect sampled pins. The detailed event plot
shows the event neighborhood even when the raw waveform window is elsewhere.
The same navigation works in a saved Diagnostics report.

In **Choose signals**, search by interface or pin name. Search filters the
choices without changing plotted rows. **Interface defaults** replaces the
selection with the current interface’s available VALID, READY, DATA and LAST
pins. Zoom keeps cursor B in view and shows the displayed edge range.

Tap a cell to move B, or enter a sampled edge in **B** and press **Go**.
Choose **Set A here** to mark a reference, then move B to measure the signed
difference B − A in cycles. **Swap A/B** returns to the reference. With
keyboard focus on the waveform grid, use the left and right arrow keys to
move B or Shift plus an arrow key to move A.

## Inspect your own design

```sh
streamscope list design.vcd.gz
streamscope analyze design.vcd.gz --clock tb.clk --reset-n tb.reset_n --interface tb.dut.m_axis --stall-limit 32 --packet-size 16 --json run.json
```

Replace paths with your names. Discovery matches a common prefix plus TVALID, TREADY and TDATA in the same scope. Names are matched case-insensitively for role suffixes. Prefixes must agree. A bare tvalid/tready/tdata group uses its scope as its label. Use `--interface` more than once to restrict the report. Multiple module scopes can describe the same wires. Do not add those counters together.

- One rising-edge domain per invocation. Supply the full clock path when several candidates exist. Select interfaces synchronous to that clock. The parser samples the last values before the timestamp containing a known 0 to 1 transition. Reset or stimulus driven at that same timestamp takes effect at the next edge. Dump all relevant pins and drive stimulus before the edge. Same-timestamp glitches, analog quantities and simulator delta ordering cannot be reconstructed.
- Conventional reset names include reset_n, rst_n, aresetn, rst and reset. Choose `--reset-high tb.rst`, `--reset-n tb.rst_n` or `--no-reset` explicitly when needed. Unrecognized reset names are ignored unless supplied. The edge index counts reset edges. A known clock becoming X or Z aborts sampling with exit 2. Utilization uses accepted beats divided by sampled non-reset edges, including uncertain edges.
- Use packed byte-aligned vectors. Missing KEEP enables every lane. Missing STRB follows KEEP. LAST defaults low. The display zeroes disabled bytes. X or Z on a required active value interrupts comparison and creates an unknown event. An unfinished offer at EOF is marked pending. Use --require-drained on analyze, apb, axil or axi4 to fail on unfinished offers. Waveform diff treats a pending offer on either side as incomplete. Missing events from an incomplete dump cannot prove correctness.
- Checks cover VALID withdrawal, changes to bytes enabled on the preceding stalled offer and changes to KEEP, LAST, STRB, USER, ID and DEST during a stall. They do not validate all AXI rules. Long stalls are legal and only flagged at the chosen threshold. Fixed packet checking assumes the capture starts at a packet boundary and counts accepted beats. The first missing LAST at the expected end is reported, then checking resynchronizes at the next accepted LAST.
- The default limit is 100 saved event windows per interface. Each includes up to four previous and four later edges. `--limit 0` keeps counts only. `--no-html` skips the report. The parser streams changes and bounds history by the selected limit. Labels, recommendations and suspected causes still require engineering review.

### Custom signal names

Use `--map pins.json` in place of discovery. Use lowercase role keys and exact VCD paths. Clock and reset use their own options.

```json
{
  "tx": {
    "tvalid": "tb.send",
    "tready": "tb.accept",
    "tdata": "tb.word",
    "tlast": "tb.end_packet"
  }
}
```

### Interpreting results

Use `--strict` in CI. A diagnostic run can write a report and exit 0 even
when it finds faults. Strict analysis exits 1 on FAIL or INCONCLUSIVE.
Invalid input returns exit 2 (ERROR). The JSON verdict describes the
checks requested for this capture. PASS means those checks completed
without a detected problem. FAIL means an observed violation or unmet
requirement. INCONCLUSIVE means missing evidence, such as unknown samples,
an unfinished offer or a packet that never reached TLAST. Confirmed faults
take precedence. A capture that ends between complete transfers can still
be shorter than intended. An AXI-Stream interface with zero accepted transfers is inconclusive even
if it never offered a beat. Use `--require transfer` to make missing activity
a failure. Report comparison rejects zero transfers on either side.

**Choose the observation boundary.** Automatic discovery infers interfaces
from signal names. Internal HLS signals may use different semantics. Select
the ports you intend to verify with repeated `--interface` flags or enter
comma-separated full names in the workspace. Only selected ports contribute
to that run. Identical saved findings at the same edge with the same kind
and detail share a navigation entry. Individual counters and windows remain
available. Coincidence alone cannot establish a common cause.

**Verify the data.** A protocol pass can still contain a wrong value.
Compare accepted transfers against a known-good simulation with
`streamscope diff good.vcd current.vcd --interface top.m_axis`.

**Choose the sampling domain.** AXI-Stream discovery also recognizes
`ap_clk`, `axis_clk`, `ui_clk`, active-high `ap_rst` and active-low
`ap_rst_n`, `axis_rst_n`, `axis_aresetn` and `m_axis_aresetn`. Set
the clock and reset explicitly for ambiguous names. Run each clock
domain separately with its own interfaces.

**Read extended VHDL states.** For VCD input, enable `--vhdl-states` on
`analyze` or `diff`, or select the VHDL option in the workspace. This
conservatively treats U, W, H, L and the dash as unknown, including weak
levels. The default parser still rejects these extensions. Unknown values
on enabled payload lanes interrupt verification.

For AXI memory buses, use `--fail-on-error` to gate observed SLVERR and
DECERR handshakes. Unknown read data does not erase a known AXI-Lite
response. Unknown data still produces a finding. For traffic with TLAST,
`--require-drained` also checks for an unfinished packet. An asserted
reset deliberately abandons outstanding packet state.

The VCD reader checks declarations, timestamps, dump blocks and vector
encodings even for unselected digital signals. Undeclared identifiers
and interrupted dump blocks are input errors. A token resembling a timestamp
can legally identify a signal if declared as its identifier.

### Compare two sites in a pipeline

```sh
streamscope analyze system.vcd --clock tb.clk --track tb.input_axis tb.output_axis --depth 4096 --strict --require-drained
```

For equal widths use this for a transparent, ordered, one-to-one stream with matching data and sidebands. Each input acceptance queues one beat. The output acceptance compares with the oldest input, allowing zero-cycle bypass. Latency is in rising clock edges. Repeat `--track` for multiple adjacent paths. Expect an empty pipeline at capture start. Reset flushes pending entries. The report stops each comparison at its first mismatch, unknown sample, unmatched output or queue overflow. Pending input at EOF is inconclusive unless the test guarantees drainage. Filters, packet edits and reordering require a different model.

For unequal widths the same command automatically compares bytes from low to high lane across accepted transfers. TKEEP removes null lanes. TSTRB distinguishes position bytes from payload. Packet ends are checked independently, including empty packets. Provide TLAST on both endpoints or neither. Use this for a single ordered stream without interleaving. ID, DEST and USER are outside this byte comparison. Latency is per matched byte including positions. Queue depth, pending and flushed counts include packet-end markers. A missing byte may only become detectable when the output ends a packet. Use both --strict and --require-drained for a complete regression.

### Coverage and regression gates

```sh
streamscope analyze clean.vcd --require stall_release --require partial --strict --no-html
streamscope compare baseline.json current.json --allow-drop 2 --allow-stall-growth 3
```

The coverage panel counts observed traffic patterns including idle, transfer, back_to_back, stall, stall_release and multi_stall. The last counts runs that reach two cycles. LAST enables last and stalled_last. KEEP enables partial. A hit records stimulus, even if the beat has another error. Require bins only where supported.

Compare also gates tracked paths. Both reports must use the same source, sink and transformation and have no pending or failed path checks. When neither report tracks paths, compare covers interface metrics only. Use diff to check transfer contents across captures.

Compare reports from the same workload, clock, reset, interface set and thresholds. Growth budgets are utilization percentage points and additional consecutive stall cycles. Added or missing interfaces, width changes, unknown cycles, pending offers and an increase in any individual finding category also fail comparison. Always use strict analysis as well when no findings are acceptable.

### Generate assertions

```sh
streamscope assertions broken.vcd --interface top.m_axis --out streamscope_checker.sv
```

Instantiate the generated checker in a testbench with its named pins wired to the stream, clk and active-low reset_n. It checks held VALID, enabled byte lanes and discovered control pins. It includes a stall-release cover property. It requires SVA support and uses disable iff for reset. It does not modify RTL or infer a bind hierarchy. Use one generated module per compilation or rename modules to avoid collisions.

### APB3

Run `bash benchmarks/apb_cdc/run.sh` with Verilator to check the
[ZipCPU APB bridge and memory](https://github.com/ZipCPU/wb2axip/tree/2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b/rtl).
Each run writes 64 words and reads them in reverse order. The bridge
generates upstream waits while memory runs at either 2.5 or 0.625 times
the source frequency. The downstream memory itself has zero wait cycles.

Under `build/apb_cdc/{fast,slow}/`, compare `s.json` (source) and `m.json`
(memory) with `access.txt`. Each log row records the side, local rising
edge and PREADY during an access. Each report uses its own clock and reset.
This test covers the shared APB3 signals and full-word accesses only.

```sh
streamscope apb peripheral.vcd --clock tb.pclk --reset-n tb.presetn --interface tb.uart --json bus.json --strict
```

Provide a scalar peripheral select and PSEL, PENABLE, PREADY, PADDR, PWRITE and PWDATA with a shared prefix. PRDATA and PSLVERR are optional. This separate text and JSON checker tracks setup, wait states, request stability, completed reads and writes. An error response increments slave_errors and is a legal bus response. Traces beginning mid-transaction can show an access without setup. The APB checker assumes an active-low reset and omits APB4 strobes and protection attributes.

Use `--fail-on-error` to exit with status 1 and a FAIL verdict for a sampled slave error, even with `--limit 0`. By default, `--strict` allows legal error responses. The checker counts PSLVERR only when PSEL, PENABLE and PREADY are all high outside reset. A known error still counts when unknown request fields prevent transaction decoding.

## Reproduce verification

```sh
bash tests/check_wave.sh
bash tests/check_wave.sh --rtl
python -m streamscope.benchmark --trials 2500000
```

The first command needs Python and Bash. The second adds Verilator, make and a C++20 compiler. It dumps the actual trace testbench and checks events at edges 819, 1376 and 1933. It also runs a generated SVA checker against one legal and one illegal lane change. GitHub Actions runs this suite on pushes and pull requests. The optional `python tests/browser_wave.py` test uses Playwright and Chromium. Set CHROMIUM to the browser executable if needed.

The large benchmark generates two temporary files in sequence. Allow about 400 MB free. Each trial has two edges. Across five million clean edges there were no findings. Across five million injected edges there were 625,000 withdrawals, 1,250,000 control changes and 625,000 payload changes. These are aggregate counts on deterministic synthetic traces. The smaller regression also checks individual event edges. Neither measures performance on customer designs or hardware.

## Verify packet transformations

Use a transformation when a block deliberately edits an ordered packet stream. Example after running `bash benchmarks/ethernet/run.sh` from the repo root:

```sh
python -m streamscope analyze build/eth/ethernet.vcd --clock ethernet.clk --reset-high ethernet.rst --interface ethernet.s_axis --interface ethernet.m_axis --transform ethernet.s_axis ethernet.m_axis ethernet --strict --require-drained
```

Repeat `--transform SOURCE SINK RULE` for separate paths. Each rule consumes packets with TLAST on both sides. Only accepted TKEEP-enabled data bytes count, in ascending lane order. Position bytes on the input are unsupported. The stream must be ordered, non-interleaved and start empty. ID, DEST and USER are outside this comparison.

| Rule | Expected output per input packet |
|---|---|
| ethernet | Zero-pad to at least 60 bytes then append four little-endian CRC-32 bytes over the padded body |
| crc32 | Append the four little-endian CRC-32 bytes directly |
| pad=60 | Extend shorter packets with zero bytes to 60 bytes |
| prefix=deadbeef | Prepend the specified hexadecimal bytes |
| strip=14 | Remove exactly 14 leading bytes, failing on shorter packets |

The first mismatch includes its output edge, one-based packet and zero-based output byte offset. A region identifies where the observed output diverged from the model. It cannot prove which RTL statement caused it. An empty result packet still requires TLAST. Prefix bytes are timed from the first accepted input beat and generated trailer bytes from the last. The default queue holds 4096 outstanding byte and boundary tokens. Increase --depth for larger backlogs. Reset clears outstanding comparisons. Use --strict with --require-drained to fail on mismatches and unfinished captures.

## Search accepted transactions

Add `--db run.streamscope.db` to an AXI stream analysis to create a new local SQLite file. Use a new filename for each capture. Each accepted, fully known beat is written once, independent of the event window limit. VCD and FST share this index.

New databases also index each observed finding by interface, edge and kind
in the `protocol` table, even at `--limit 0`. This includes unknown samples
and configured limits. Large numbers of findings increase disk use. Details
can include payload values, so treat the database like the source waveform.

```sh
python -m streamscope demo example.vcd
python -m streamscope analyze example.vcd --db example.streamscope.db
python -m streamscope transactions example.streamscope.db --packet 2 --data 0x29
python -m streamscope transactions example.streamscope.db --start 55 --end 95 --min-wait 1
python -m streamscope transactions example.streamscope.db --interface top.m_axis --limit 0 --csv selected.csv
```

For deep pages use the previous page's final raw tick and full stream name.
For example, after tick 750 on `top.m_axis`, run

```sh
streamscope transactions run.streamscope.db --after 750 top.m_axis --limit 100
```

Keep other filters unchanged. The cursor excludes the specified row and
includes later stream names at the same tick. Use the original interface
name if CSV export added a protective apostrophe. Choose either `--after`
or `--offset`. New databases index each stream by tick, which costs extra
space and build time. Older databases still work. Rebuild them for the
new index. Run `python -m benchmarks.validation.search` from the repository
root to compare median page times on 200,000 synthetic rows.

The HTML exporter writes batches of 128 rows and retains the 50,000-row
limit. Opening the report in a browser still loads the exported data.
Use CSV for larger exports. Temporary waveform comparisons skip the
secondary search indexes because they use the primary transfer keys.

Tick bounds are inclusive in the waveform's native units. Filtering after analysis preserves the preceding stall history. The default page shows 100 rows. Use --offset and --limit for paging, --last for packet ends and --beat for a one-based transfer number. Data is the exact normalized word with disabled bytes zeroed. Wait counts consecutive stalled edges immediately before acceptance. Beat and packet numbers are per interface. Packet numbers describe observed TLAST segments in wire order without deinterleaving. An interrupted packet gets a new number after reset or unknown samples. With no TLAST signal the packet field is blank. The capture table records the clock, time unit and sampled edge count. Databases and exports may contain private payloads.

### Browse accepted transfers offline

```sh
python -m streamscope transactions run.streamscope.db --limit 0 --html transfers.html
```

Open the standalone file in a browser. Search by interface, data, packet,
minimum wait or time range. Browser filters only see exported rows. The CLI
defaults to 100 rows. Use `--limit 0` for all matches up to 50,000 per HTML
file. For larger runs, narrow the selection or export CSV. Anyone with the
HTML can read all included payloads, even when filters hide them.

### Inspect a pipeline in the workspace

Choose **Try pipeline demo** to compare three transparent stages. The
interfaces pass individually. At accepted beat 5 the buffer has 0x12340005
and the output has 0x12340105. Select the edge buttons in the stage table
to inspect the surrounding raw samples, including masked data lanes.
The workspace embeds up to four edges on either side from the loaded
window. For a missing window, load the indicated starting edge. Database-only
CLI reports have accepted transfers but no raw signal samples.

For your own VCD, add stages in signal-flow order. Use the arrows to
reorder them or × to remove a stage. Set **Cycles per link** to a
nonnegative limit or leave it blank. **Compare path** includes interface
checks. The workspace verdict combines the path and all analyzed interfaces.
Changing the path or budget removes the previous comparison.

The suggested link prioritizes failures over incomplete comparisons,
then the earliest accepted beat number and finally upstream order.
For a paired content mismatch, `focus.matching_stages` lists consecutive
stages agreeing with each side at that beat. For example, if A and B
accept 0x41 and C and D accept 0x45, inspect B → C first. The lists stop
at the first link that did not match through that beat or at an unknown
sample before acceptance. They are omitted or null for missing beats,
timing-only failures, reversed edge order or uncertain endpoints. This describes observed
agreement, without proving that a specific transfer propagated.

The stage table follows that ordinal across interfaces. A dropped beat,
insertion or reset can break alignment. Changed bytes are shown only
where both stages enabled the lane with KEEP and STRB. These observations
cannot establish which RTL statement caused the divergence.

### Find the first failing pipeline link

After analyzing a capture with `--db run.db`, supply interface names in
physical order. For the upstream bench, use

```sh
python -m streamscope pipeline run.db bench.in bench.mid bench.out
python -m streamscope pipeline run.db bench.in bench.mid bench.out --max-latency 40 --json
```

Each adjacent pair compares accepted beats in order, including raw data,
masks, LAST and sidebands. Peak latency is measured between handshakes in
clock cycles through the first failure per link. The optional budget applies
to each link separately. Exit 0 means all matched, 1 means divergence or
latency failure, and 2 indicates invalid input (including an empty stage).

New databases record exact signal aliases. Pipeline rejects repeated pin sets even when stage names differ. Rebuild older databases to enable this check. The workspace counts distinct interfaces, while transaction rows retain aliases.

Use same-clock transparent stages with identical fields and a drained
capture. Rebuild older databases with analyze --db using a fresh output path.
Pipeline checks require interface widths and interruption records. A comparison
spanning a reset or unknown sample fails even when the beat values match.
Strict mode also fails on an offer still waiting at capture end.
A one-beat shift matching up to three following beats suggests insertion
or loss. Repeated values and multiple errors make these hints ambiguous.
A possible adjacent swap requires two distinct transfers matching in
reverse order across all recorded fields. Both inputs must be accepted
by the first output edge. One or two following transfers must match in
order within the same uninterrupted window. A competing one-beat shift
remains ambiguous. The JSON issue includes the second pair and the number
of following matches in `swap`. This hint does not prove the RTL reordered
data. The mismatch still fails the ordered path check.

### Investigate a failing stage

Run `pipeline --strict` or use **Compare path** in the workspace. The
stage observations in the report distinguish two kinds of evidence.

- Input and output events belong to the focused link. Each side shows
  up to eight protocol observations after the previous accepted transfer
  or latest interruption through the acceptance edge. Zero
  `edges_before` means the event coincided with acceptance.
- Separate interface events can reveal a withdrawn offer even when all
  accepted words match. Each stage contributes its first protocol
  violation, falling back to a configured limit and then an unknown
  sample. The report skips repeats of linked events and shows at most
  eight separate events.

The JSON `investigation` includes observed edges, ticks, signal details
and suggested RTL checks. Timing does not prove causation. A missing
event does not rule out a data error. Rebuild older databases with
`analyze --db` to get event timing. Their original counts still apply.

### Recovering alignment after a pipeline mismatch

For a transparent, ordered link, the first mismatch remains a failure.
The optional JSON field `links[].issue.alignment` describes a possible
explanation. StreamScope checks offsets of one through eight transfers
and exchanges of two adjacent runs totaling up to eight transfers. It
requires three consecutive matches across every recorded field with
feasible input and output edge order. An extra run counts as a possible
duplication only if it repeats the immediately preceding matched run.
A complete exchange of distinct beats takes precedence over a partial
shift explained by that exchange. Competing explanations otherwise
produce `kind: ambiguous`.

For a unique candidate, `input_beat` and `output_beat` are the first
matching ordinals after the change. `matched` counts up to 64 consecutive
matches from there. When both sides have another observation inside
that window, `next_difference` records where agreement broke again.
The offline table and JSON `first_match` and `last_match` pairs show the
input and output evidence at both ends. The `stop` field distinguishes
`difference`, `limit` and `end_of_window` (capture end or interruption).
Recovery stops at reset or unknown boundaries. It checks contents and
edge order, leaving latency limits and the original verdict unchanged.
A missing tail alone cannot establish loss. Extend the simulation through
drain. Use the existing byte or transform checks for width or payload changes.

Add `--strict` to `pipeline` to fail on any recorded finding for a named
stage, including configured stall and packet checks. JSON separates these
counts in `findings` from link mismatches. Reanalyze older captures into a
fresh database. Rebuild older captures to include interface widths and reset boundaries.

### Try a generic ready/valid pipeline

Run `bash benchmarks/zipcpu/run.sh` with Verilator, Python, curl and
sha256sum. It verifies a pinned [ZipCPU skid buffer](https://github.com/ZipCPU/wb2axip/blob/2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b/rtl/skidbuffer.v)
and chains two instances under periodic backpressure. Copy
[the pin map](benchmarks/zipcpu/pins.json) for a design with custom names.
This assumes the source holds valid and data until accepted.

The bench independently checks 512 ordered words. Open `build/zip/report.html`
for stalls and inspect `links.json` and `budget.json` in the same directory.
The two links peak at five and six cycles. The five-cycle limit deliberately
fails the second link to test localization. This is a workload-specific
latency example, not a defect in the upstream design.

For unfamiliar generic ready/valid designs, try

```sh
python -m streamscope list build/zip/chain.vcd --suggest-map candidates.json
python -m streamscope analyze build/zip/chain.vcd --map candidates.json --clock chain.clk --reset-high chain.rst
```

Review the new JSON file between commands. Discovery groups valid, ready
and data by scope and optional underscore prefix (for example rx_valid).
For i_valid and o_valid it pairs the opposite direction's ready signal.
Exact waveform aliases collapse to one candidate. Controls must be scalar
and data byte aligned. Check handshake semantics and add any relevant
sidebands yourself. Arbitrary names such as offer/accept still require a
manual map unless a recognizable alias exists. Existing files are protected.

### Read a diagnosis

The CLI and offline report show suggested checks alongside the observation.
JSON exposes them as `streams[].events[].hint`, `paths[].first_problem.hint`
and `links[].issue.hint` when those findings exist. For a withdrawn offer,
inspect the interval from the reported start of backpressure through the
event edge. If KEEP and data differ together, verify the byte mask first.
These suggestions use local rules. They cannot identify the responsible
RTL assignment from the waveform alone.

### Inspect a pipeline offline

```sh
python -m streamscope pipeline run.db bench.in bench.mid bench.out --html pipeline.html
```

Open the new file locally and select any link. The first failing link opens
automatically. The report embeds up to five accepted transfers per side,
including payloads, around the divergence or at the end of a matched link.
It omits idle cycles and raw waveform transitions. Use the edge and tick
to locate the original samples. Peak latency covers the compared prefix.
Add `--strict` to see recorded interface counts. A report is written even
when comparison exits 1. Choose a fresh output filename for each run.

### Measure throughput and backpressure

Pass `--clock-mhz 125` to `analyze` to estimate decimal MB/s at an assumed
125 MHz. Without a frequency, use data bytes per cycle. Select an interface
in the HTML performance table to inspect its findings.

- Data bytes count accepted lanes with both KEEP and STRB set. The existing
  Bytes card counts KEEP alone, including position bytes.
- Capacity used divides data bytes by bus bytes per beat times non-reset
  cycles. Idle and unknown cycles remain in the denominator. Unknown
  transfers contribute no measured bytes, so inspect the unknown count.
- Blocked cycles have VALID high and READY low. Ready gaps have READY high
  and VALID low. Both may be intentional. The table shows the earliest
  longest stall on each interface, inclusive of both listed edges.
- JSON `streams[].performance.blocked_fraction` divides blocked cycles by
  blocked plus accepted cycles. It is null without observed offers.

Compare related interfaces under the same workload. A stall can propagate
through several stages. Counts alone cannot identify the component at fault.

### Trace overlapping backpressure

After running the ZipCPU benchmark, use

```sh
python -m streamscope analyze build/zip/chain.vcd --map benchmarks/zipcpu/pins.json --clock chain.clk --reset-high chain.rst --pressure source middle sink --html pressure.html
```

List distinct interfaces on one clock in data-flow order. At each source
stall onset, every stage must be stalled, with starts ordered from sink
back to source. Equal edges are allowed. The report counts fully simultaneous
starts separately within matches. Lag measures source minus sink start edge.
JSON and HTML save the first `--limit` matches, while totals cover the run.
Reset or an unknown active sample breaks that stage's stall. Nonoverlapping
delays are missed and independent stalls can coincide. Use timing as an
investigation lead. It does not prove causation or affect strict exit codes.

### Compare two waveforms

```sh
python -m streamscope diff clean.vcd failing.vcd
python -m streamscope diff clean.vcd failing.vcd --strict-timing --json
python -m streamscope diff clean.vcd failing.vcd --context 4
```

Use identical stimuli, clock domains, reset schedules, capture lengths and
interface names. Clock, reset, pin map and repeated --interface selections
apply to both files. The command uses temporary local SQLite storage for
both runs. Allow space for their accepted transfers and indexes.

The text summary starts with the earliest confirmed mismatch between
two accepted transfers, ordered by **current capture edge**. All interfaces
tied at that edge are shown. For example, a change from `0x12340005` to
`0x12340105` highlights lane 1 with XOR `0x01`. Lane 0 is the least
significant byte. Only lanes enabled by KEEP and STRB on both sides
contribute to the byte list.

For each confirmed paired mismatch, inspect `protocol.baseline` and
`protocol.current` on the mismatch in JSON. Each window starts after the
previous accepted transfer or most recent reset, whichever came later,
and ends on the mismatched transfer. The first eight findings per side
cover withdrawn VALID, changed controls or payload, and invalid byte
qualifiers. Check `truncated` for omissions and `edges_before` for distance
from acceptance (zero means the same edge). These observations establish
timing only. A nearby finding may be unrelated to the mismatch.
This evidence remains available with `--context 0`.

For confirmed data mismatches, `changed_bits.rising` lists TDATA bits
that changed from 0 in the baseline to 1 in the current capture.
`changed_bits.falling` lists the reverse. Indices start at bit 0 of
the least significant byte. For example, the change above sets bit 8.
The terminal shows up to 16 indices per direction per interface.
Use `--json` for all indices. Empty lists mean that no jointly enabled
data bits differ. Uncertain alignment and missing beats omit this field.
These differences compare accepted words across runs, not transitions
between adjacent clock edges.

In JSON, `first_divergence` contains `edge` and `sites`. Each site includes
the interface name, both transfers, changed fields and, for data changes,
the affected bytes. The field is null when no confirmed paired mismatch
exists. Check `verdict` separately. Count differences, timing changes,
and uncertain alignment after unknown samples remain in `streams`.
A mismatch identifies where to inspect the waveform. It cannot establish
which RTL block caused the change.

For each interface with a transfer mismatch, `--context N` shows up to
N accepted beats before and after the first mismatch in each capture.
The default is 2, the maximum is 32, and 0 omits neighboring data.
In JSON, look under `first_mismatch.context.baseline` and
`first_mismatch.context.current` for the `before` and `after` lists.
The mismatching beat itself remains in the original baseline/current fields.
For a missing tail, the shorter capture shows only preceding transfers.

Each side stops at its own reset or unknown sample. Neighboring rows
are observations in local transfer order. After a drop or insertion,
equal beat numbers may represent different transactions. Context
does not affect verdicts. Reports can expose additional payload data.

Each interface is aligned by accepted beat number through the first
mismatch. A missing or inserted beat can look like changed data. The
first timing change in the matching prefix compares rising edge number
and wait cycles. It does not measure end-to-end pipeline latency.

Exit 1 flags changed transfers, added/missing/resized interfaces, increased
finding counts by kind, lower payload bytes per cycle or longer peak stalls.
Unknown samples, open packets and empty streams fail as inconclusive.
A changed reset schedule is inconclusive even when the accepted values match.
The comparator checks every mapped role and its bit width, including TLAST.
Rebuild old JSON baselines before using compare. The reset schedule records
transitions by sampled edge and distinguishes a missing reset signal. Timing changes
alone fail only with --strict-timing. Exit 2 indicates invalid input.
Use compare on JSON reports for configurable utilization and stall budgets.

### Benchmark large VCD captures

Run each command separately from the repository root. The temporary
directory must have room for one uncompressed capture plus 100 MB.
Use `--directory .` to put temporary storage on the current volume.

```sh
python -m streamscope.scale --mb 100
python -m streamscope.scale --mb 100 --fabric
python -m streamscope.scale --mb 100 --partial
python -m streamscope.scale --mb 100 --packed
python -m streamscope.scale --mb 1000 --fabric
python -m streamscope.scale --mb 10000 --fabric
```

The dense and fabric profiles drive one 32-bit stream with one stalled cycle per transfer.
The final transfer changes a held byte. Each run checks the edge, transfer,
stall and byte counts, plus exactly one payload finding at the final edge.
The fabric profile also toggles a separate 8192-bit vector every cycle.
The parser reads this signal but skips its value during analysis. Dense
captures have many more active edges per MB.

The partial profile uses a 512-bit stream with 63 enabled byte lanes
and compact binary literals. Add `--packed` to any profile to put all
value changes on one line. The VCD reader splits 65,536-character blocks,
carrying incomplete tokens across reads. Memory still depends on the
longest token, signal declarations and selected report windows.

JSON reports decimal bytes and MB/s, rising edges/s, elapsed analysis time
and peak process RSS in MiB on Linux and macOS (null elsewhere). RSS includes
the interpreter and fixture generator. Time excludes generation, HTML and
database export. The OS may cache the freshly written file. Compare only
like workloads and repeat on your target machine before sizing a CI job.

Single runs on Linux with Python 3.12.16, using the analyzer at 916ce69.

| Profile | Target | Rising edges | Scan seconds | Peak RSS MiB |
|---|---:|---:|---:|---:|
| Dense | 100 MB | 1,390,778 | 14.769 | 11.000 |
| Fabric | 100 MB | 12,104 | 0.320 | 11.125 |
| Fabric | 1 GB | 120,986 | 3.208 | 11.000 |
| Fabric | 10 GB | 1,209,534 | 35.287 | 10.875 |

All four checks passed. The dense 100 MB file exercised more clock edges
than the 10 GB fabric file. These synthetic runs do not establish a memory
bound for designs with many signals, interfaces or retained event windows.

### VCD optimization measurements

Single scans on Linux with Python 3.12.16, using the same deterministic
generator. The dense 100 MB and fabric 1 GB rows compare consecutive
runs of the optimized code and the original at 1b3ae62. The other two
baselines come from the earlier table above and may reflect different
host load.

| Profile | Size | Original seconds | Optimized seconds | Speedup |
|---|---:|---:|---:|---:|
| Dense | 100 MB | 15.199 | 8.241 | 1.84× |
| Fabric | 100 MB | 0.320 | 0.200 | 1.60× |
| Fabric | 1 GB | 3.191 | 1.764 | 1.81× |
| Fabric | 10 GB | 35.287 | 21.722 | 1.62× |

Every optimized scan detected the final-edge fault. Peak process RSS
ranged from 10.875 to 11 MiB. The parser skips conversion of unselected
vectors. The decoder processes fully enabled data as one word and keeps
per-lane checks for partial masks.

### Inspect sampled waveforms in the app

Run `python -m streamscope app` and open Diagnostics. Choose signals from
multiple detected interfaces. Click a cell to move cursor B, then Shift-click
another cell to set A. The difference is in rising edges. Zoom changes the
number of visible edges. Use the slider or arrow buttons to pan.

This is a synchronous view of raw interface pins immediately before the
rising edge. It includes disabled data lanes and omits transitions between
samples. Only export a diagnostic report if those raw values can be shared.

Selecting a saved finding moves B when the edge is in the current window.
For later events, enter the suggested start edge and choose Load window.
The app rescans the file with the same analysis settings. Reports retain
one window of up to 2,048 edges, reduced for wide or numerous signals.
Findings and metrics still cover the entire capture.

### Check an AXI4-Lite register bus

```sh
python -m streamscope list registers.vcd
python -m streamscope axil registers.vcd --interface top.s_axi --clock top.aclk --reset-n top.aresetn --strict --require-drained --json lite.json
```

Start before the first request. Use a single clock and a complete 32- or
64-bit Lite bus with all five channels sharing a prefix. PROT fields are
optional. Discovery excludes common burst signals. This CLI check does
not cover full AXI4 or prove protocol compliance.

The monitor pairs accepted AW and W items in order, including data-first
writes. Response VALID requires previously accepted requests. Early offers
are counted per edge. For completed transactions, cycles run from the last
required request handshake to the response handshake, including response
backpressure. Disabled WSTRB lanes read as zero. Reset clears pending state.
Unknown active samples interrupt the affected read or write direction and can cause later unmatched
responses. A partial capture can also produce unmatched responses.

- `--strict` fails on findings, unfinished traffic or zero active samples.
- `--fail-on-error` also lets CI reject completed SLVERR and DECERR responses.
- `--require-drained` fails on held offers or queued requests at the end.
- `--limit` caps saved transactions and events separately. `--depth`
  bounds each request queue (default 4096). Overflow stops analysis.

### Reproduce AXI4-Lite RAM timing

Run `bash benchmarks/axil_ram/run.sh` with Python, Verilator, curl and
sha256sum. It verifies a [pinned verilog-axi RAM](https://github.com/alexforencich/verilog-axi/blob/516bd5dadc3365b7f9e225d2af8fe0b8d804fe53/rtl/axil_ram.v).
Inspect the VCD, JSON and CLI log under build/axil_ram for each case.
Each simulation checks 32 writes and 32 reads against the RAM directly.
The driver alternates address-first and data-first offers. The RAM
accepts the channels together. This exercise has one request in flight.

In raw mode the first BVALID coincides with AW and W acceptance at edge 9.
The first RVALID coincides with AR acceptance at edge 14. StreamScope
requires an earlier request handshake, so strict mode reports 64 findings
despite correct readback. This records a checker observation on this
configuration, not an independently adjudicated upstream defect.

In clean mode the testbench delays visibility of each response until
after acceptance while READY remains low. The other three modes inject
one fault each on that observed bus. Expected findings are an unsolicited
B response at edge 5, withdrawn RVALID at edge 100, or changed RDATA at
edge 101. The script checks exit codes, event channels and edges, and
every address and data word. The upstream source stays unchanged.

### Interpret early AXI4-Lite responses

Arm IHI 0022H section A3.3.1 describes request and response dependencies.
The [ZipCPU AXI-Lite slave properties](https://github.com/ZipCPU/wb2axip/blob/2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b/bench/formal/faxil_slave.v#L672-L688)
also check outstanding requests when BVALID or RVALID is asserted.

For an early response, JSON records missing dependencies accepted on this
edge in `accepted_now` and the rest in `unobserved`. The reason is
`same_edge` if all missing dependencies handshake now, or `no_prior_request`
if any remain unobserved. A response for an older outstanding transaction
can legally coincide with the next request.

The RAM benchmark now compares the channel and edge of every timing
finding with a separate synchronous monitor in the testbench. That monitor
only covers the benchmark's single-outstanding workload. The check validates
the timing observation independently of VCD parsing. It is not a formal proof.

### Reconstruct AXI4 memory-mapped bursts

```sh
python -m streamscope list memory.vcd
python -m streamscope axi4 memory.vcd --interface tb.m_axi --clock tb.aclk --reset-n tb.aresetn --strict --require-drained --json bursts.json
```

Use one complete, single-clock AXI4 interface with conventional AW, W,
B, AR and R names, explicit IDs, LEN, SIZE, BURST, LAST, STRB and RESP.
Start before any requests. The checker compares stalled RDATA and WDATA
through the acceptance edge. Read comparisons use the current burst byte span.
Write comparisons use WSTRB. Changes on lanes active in both samples are
reported alongside metadata changes. Optional sidebands and exclusive access
semantics remain outside coverage.

- Reads use a FIFO per ID, so different IDs can interleave. Write beats
  pair in AW order even when data arrives first. B responses match
  completed write bursts by ID. The monitor assumes FIFO completion
  within an ID. Same-ID swaps with identical observable metadata cannot
  be distinguished.
- Transactions record the address, ID, declared and received lengths,
  bytes per beat, burst encoding, error count and address-to-completion
  cycles. Burst codes 0, 1 and 2 mean FIXED, INCR and WRAP.
- Checks cover control holds, premature or unmatched responses, LAST
  position, transfer size, FIXED length, WRAP length and alignment,
  reserved burst encoding and INCR crossings of 4 KiB. After a malformed
  LAST, observed boundaries drive recovery. Later findings can cascade.
- Reset flushes all tracking. Unknown active metadata interrupts the affected direction. Use --strict for
  findings, --require-drained for truncated requests or held offers,
  and --fail-on-error for matched SLVERR or DECERR beats. The depth
  budget applies separately to outstanding reads, writes and unpaired
  W beats. The limit caps saved transactions and findings separately.

### Check AXI4 concurrency in simulation

Run `python -m unittest discover -s tests -p test_wave_axi4.py`.
Seed 1706 generates clean and corrupted VCDs with 16 outstanding reads
and 16 outstanding writes across four IDs. A separate schedule supplies
the expected completion edges, byte values and source writes. The test
interleaves read beats, reverses write response order across IDs and
stalls responses. A separate overlapping-write case checks that only
contested bytes lose attribution until a later unambiguous write.
These traces are synthetic. The external RAM below exercises a different
workload.

The AXI4 tests also exercise 64-bit synthetic traces with 1-, 2- and
4-byte INCR transfers. Explicit byte addresses check unaligned starts,
bus-word rollover and partial writes. Stalled transfers vary inactive
lanes through X and Z. Separate cases verify active-lane diagnostics,
illegal strobes and the 4 KiB boundary.

### Validate AXI4 reconstruction against external RTL

Run `bash benchmarks/axi_ram/run.sh` with Verilator, curl, sha256sum
and Python. The script checks the digest of the pinned
[verilog-axi RAM](https://github.com/alexforencich/verilog-axi/blob/516bd5dadc3365b7f9e225d2af8fe0b8d804fe53/rtl/axi_ram.v).
Each of the clean, cross and corrupt scenarios writes and reads 1,022 words in 18 INCR bursts per direction
with read/write overlap, response backpressure and reused 4-bit IDs.
The bench checks actual RAM readback. Python separately checks reconstructed
addresses, IDs, sizes, lengths, response errors and findings.

The last 256-beat burst begins at 0x8C00 in clean mode and ends at
0x8FFF. In cross mode the driver deliberately starts it at 0x8FFC.
Expect one boundary finding on AW and another on AR even if readback
succeeds. This exercises a driver violation, not a RAM defect. See
build/axi_ram/{clean,cross}/result.json. The workload has at most one
outstanding burst per direction. It does not validate interleaved reads.

The same script runs seeds 1704 and 1705 with and without injected read
faults. Each seed initializes 256 bytes, then issues 64 partial or full
write bursts with immediate readback. IDs, burst lengths, byte enables,
write gaps and response stalls vary. These aligned 32-bit INCR bursts
run sequentially so each byte has an unambiguous source write.

Inspect `build/axi_ram/seed-1704-corrupt/` for the generated stimulus
(`vectors.txt`), simulator handshakes (`edges.txt`), waveform and JSON.
Each corrupt run flips 16 bytes on the observed read bus. Eight come
from earlier writes because the latest strobe left those bytes unchanged.
The checker verifies the source write response edge for each finding.

Seed 1707 runs 1-, 2- and 4-byte INCR transfers at every starting
lane on the 32-bit external RAM. Each run initializes 64 bytes, sweeps
the offsets twice under response backpressure, then checks the full
region after a zero-strobe burst. The simulator compares raw RAM words
against the byte model before injecting any read faults.

In `build/axi_ram/seed-1707-corrupt/`, expect exactly 24 readback
findings. Twelve target newly written first-beat bytes and twelve target
last-beat bytes preserved from earlier writes. Additional changes outside
the active read lanes must produce no findings. Both runs check 560 bytes
each. These bursts run sequentially with one outstanding request.

The `paired` and `paired_fault` runs hold the first response while the
RAM accepts a second address. Each run checks 64 reads and 64 writes.
Pairs alternate between distinct IDs and repeated IDs. The simulator's
`edges.txt` must show two reads and two writes outstanding together in
all 31 overlapping pairs of read and write bursts. The checker compares
completion edges and verifies that each of 32 corrupted reads in
`paired_fault` points to its own source write. This RAM responds in order.

The `banks-clean` and `banks-fault` runs connect two instances of that
RAM to a testbench-controlled response selector. Address bit 6 selects
the bank. The selector returns the second write response first and
alternates read beats between two IDs under backpressure. The simulator
checks raw data before flipping one bit on each final beat in fault mode.
The checker compares every accepted read ID in `edges.txt` with the
planned order and verifies the source write for each of 32 faults.
The testbench controls ordering. Neither RAM reorders requests internally.

### Check RAM data integrity

```sh
python -m streamscope axi4 memory.vcd --interface tb.m_axi --readback --strict --require-drained
```

The checker derives allowed WSTRB lanes for each FIXED, INCR or WRAP
beat, including an unaligned first transfer. Enabled lanes outside that
mask are findings. Partial and all-zero strobes are permitted.

Use optional readback only on ordinary RAM with one observed writer and
no hidden updates, aliases or register side effects. It stores enabled
bytes from successful OKAY writes and compares them on successful reads
whose addresses were accepted after the write response. Reset and unknown
metadata clear the model. Unknown history, overlapping pending writes to
the same byte and failed responses can leave bytes unverified. Inspect
checked_bytes and skipped_bytes before interpreting a pass. Memory use
grows with distinct written bytes. By default at most 1,048,576 distinct
byte addresses are tracked, including pending writes. This limits address
count, not process memory. Exceeding the budget aborts analysis with exit 2.
Set --max-readback-bytes on axi4, repro or replay to adjust the limit. This is a sparse simulation scoreboard,
not a cache coherence or exclusive access model.

The RAM benchmark also runs a corrupt case. The bench flips one observed
bit at beat 43 of burst index 8 while checking the original RAM output
separately. Expect one readback mismatch at byte address 0x20AA.

### Inspect AXI4 memory in the local workspace

Run `python -m streamscope app`, choose **AXI4 memory** and set the
interface if discovery finds several buses. For the RAM benchmark enter
`bench.s_axi`, clock `bench.clk` and active-low reset `bench.reset_n`.
Enable RAM readback only under the assumptions above. Load
`build/axi_ram/corrupt/bus.vcd` and select the mismatch at edge 619.
The byte finding shows expected and observed values and filters the timeline
to 0x20AA. Choose **Source write** to inspect the write acknowledged at
edge 561 or **Affected read** to return to beat 43 at 0x20A8–0x20AB.
Use **Previous** and **Next** to step through saved byte findings.
**Clear filters** restores the full timeline.

A disabled link means the burst is absent from the saved report. A FIXED
write can touch the same byte more than once, so the report links to the
burst without picking a write beat. The evidence shows where the byte
diverged from the RAM model. It cannot identify a faulty RTL statement.

The handshake waveform follows the selected finding or burst. Choose
**Address** or **Completion** to jump between handshakes. Click an edge
or use **−1** and **+1** to inspect the sampled levels. Signals show
the whole bus just before each clock edge, including unrelated IDs.
The display preserves X/Z values and includes reset when available.

The workspace saves six edges on each side of up to 2,000 accepted
address requests, 2,000 saved completions and 2,000 findings. Overlapping
windows share samples. Missing edges cannot be navigated and the Address
button is disabled if its sample was omitted. The trace stores handshake,
LAST and reset levels only. The command-line JSON format is unchanged.

The map describes declared ranges before write strobes. Click a beat to
filter by its first byte. The local report saves up to 2,000 completed
bursts and 2,000 events. Its timeline and outstanding graph use only saved
completions. Peak counts include the full capture. Save report preserves
the interactive view locally.

### Reduce a failure and replay it without the original waveform

From the repository root with a fresh output directory, try

```sh
python -m streamscope demo example.vcd
python -m streamscope repro example.vcd example-case --protocol axis --clock top.clk --reset-n top.reset_n --interface top.m_axis
python -m streamscope replay example-case --junit replay.xml
```

For the external RAM benchmark, first run `bash benchmarks/axi_ram/run.sh`.

```sh
python -m streamscope repro build/axi_ram/corrupt/bus.vcd ram-case --protocol axi4 --interface bench.s_axi --clock bench.clk --reset-n bench.reset_n
python -m streamscope replay ram-case
```

Use `axis` for AXI4-Stream, `axil` for AXI4-Lite or `axi4` (default) for
ordinary single-writer RAM. AXI4 extraction enables readback, so avoid
peripherals, hidden writes and cache aliases. Supply the exact discovered
interface, clock and active-low reset names. Start before the relevant
requests and keep enough free space for the sampled prefix.

Open index.html locally. Keep it with trace.vcd and case.json. The case
contains raw signal values including disabled lanes. Review it before
sharing. Each run selects the first finding, tries a short window with
request context and widens it as needed up to the entire prefix. This
does not guarantee a minimal trace. In the RAM benchmark the original
1,773 edges reduce to 319. Byte 0x20AA still differs at the final edge.

The trace renames the bus to replay.bus and samples before rising edges.
Each saved edge is two synthetic ticks apart. Use the manifest for
original coordinates. Inter-edge transitions, internal RTL state, logic
outside the interface and later faults are omitted. Replaying checks
the recorded observation against StreamScope. Testing a fix requires
resimulating the design with the original stimulus.

Replay exits 0 when the first finding matches, 1 for a changed or absent
finding, and 2 for input errors. A passing JUnit test means the expected
failure still reproduces. Choose a fresh XML filename for each run.

Version 2 cases record SHA-256 digests for the sampled trace and canonical
manifest fields, including the original interface and timestamp. Replay
compares normalized events and checks edge coordinates. These checks
detect accidental edits. They cannot authenticate a replacement case or
independently establish the original timestamp without the source capture.
Regenerate legacy cases when possible. To inspect a trusted older case,
run `streamscope replay CASE --allow-legacy`. Version 1 still checks the
trace digest. Unversioned cases have no digest protection. Mixed versions
and duplicate manifest keys are rejected even with explicit opt-in.
Regenerate old AXI4 or AXI4-Lite changed events without signal evidence
from their original waveforms. New events include old and new values
for each changed field. Extraction stages all three files next to the
destination and renames the completed directory into place.

### Stream byte qualifiers

On an active, known TVALID offer, a high TSTRB bit with the corresponding
TKEEP bit low triggers a qualifier finding, including during stalls.
The diagnostic reports a bit mask with lane zero in the low bit. Each
offending sampled cycle counts once. TKEEP high with TSTRB low is a legal
position byte. When TSTRB is absent it defaults to TKEEP. See Arm IHI 0051,
byte qualifiers. Use --strict to fail CI on findings.

See the [release checks](RELEASE_CHECKLIST.md) for validation scope.
