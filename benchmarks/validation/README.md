# Stream verification

Run from the repository root with Python 3.10 or later.

```sh
python -m benchmarks.validation.generated --seed 413 --rounds 64
```

Each seed produces eight captures. Three controls exercise stable stalls,
disabled-byte changes and reset during a pending offer. Four inject one
withdrawal, LAST change, enabled-bit change or illegal byte qualifier.
An unknown active word must be inconclusive. The generator derives expected
accepted edges, waits, normalized data and event locations from the stimulus
before writing VCD. The analyzer must reproduce the exact sequences with
report windows disabled. Failure includes the seed and case. Repeat a seed
with `--rounds 1` in the same Python version.

The command exits nonzero on the first discrepancy. A successful JSON
summary counts trials, not distinct bugs or a population accuracy estimate.
The normal waveform test suite runs ten rounds across 8–128 bit widths.

## Pinned external captures

```sh
python -m benchmarks.validation.external
python -m benchmarks.validation.external --offline
```

The first command needs curl on PATH for missing files. It downloads only
the VCDs listed in [captures.json](captures.json) at exact upstream revisions
into `build/validation`. Every file is SHA-256 checked on every run. No
upstream code runs. The second command requires the complete cache.
Use `--cache PATH` to choose another directory. Both commands fail on
missing or altered input, analyzer errors, or differences in verdict,
accepted transfer count, stall count or ordered event edges and kinds.

| Upstream | Scope |
| --- | --- |
| [TraceWeave](https://github.com/gokeshenzhen/TraceWeave) | FIFO pause before and after repair |
| [shem_kurs](https://github.com/pluttan/shem_kurs) | Buffer input stability and VALID |
| [RTL](https://github.com/Karmorant/RTL) | Parameterized module output under stall |
| [wtf](https://github.com/xtrollyj00/wtf) | Withdrawal, payload, unknown and qualifier fixtures |
| [100 Days of SystemVerilog](https://github.com/RKNAGA18/100-Days-of-SystemVerilog) | Day 8 stream payload change |

These expectations describe the selected signal groups in the pinned
captures. They do not establish defects in the current upstream projects.
A successful replay can contain expected FAIL verdicts. Count each trace
once and keep this evidence separate from the historical RTL regressions.
Do not commit cached VCDs. Review the upstream terms before redistributing.

The simulation release gate runs both suites and prints JSON summaries.
For a new input, pin the revision, hash the original bytes, identify the
clock, reset and intended interface, then check the pre-edge values
independently before recording expectations. Never regenerate expected
results from the implementation under test.
