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
