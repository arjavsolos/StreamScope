"""Run from the repository root with python -m benchmarks.parity.check."""
import random
from collections import Counter
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from streamscope.analyze import analyze


def vectors():
    rng = random.Random(1349)
    for i in range(2048):
        yield (0, 0, 0, 0, 0, 0)
        keep = rng.randrange(16)
        data = rng.getrandbits(32)
        last = rng.randrange(2)
        yield (1, 1, 0, last, keep, data)
        if i % 2:
            keep ^= 1 << rng.randrange(4)
        if i % 3:
            data ^= 1 << rng.randrange(32)
        yield (1, int(i % 11 != 0), rng.randrange(2), last ^ int(i % 7 == 0), keep, data)


    # Longer runs exercise consecutive stalls, sticky faults and reset recovery.
    for _ in range(64):
        yield (0, 0, 0, 0, 0, 0)
        for _ in range(64):
            yield (1, rng.randrange(2), rng.randrange(2), rng.randrange(2),
                   rng.randrange(16), rng.getrandbits(32))


FIELDS = ("cycles", "beats", "packets", "bytes", "stalled", "longest",
          "first_fault", "first_fault_cycle", "saturated")
MASKS = {"withdrawn": 1, "control": 2, "payload": 4}


def reference(rows):
    """Model short, two-state trials independently of StreamScope's decoder."""
    samples, events = [], []
    totals = dict.fromkeys(FIELDS[:6], 0)
    held = None
    cycles = beats = packets = size = stalls = longest = run = first = at = 0
    for edge, (reset_n, valid, ready, last, keep, data) in enumerate(rows, 1):
        if not reset_n:
            cycles = beats = packets = size = stalls = longest = run = first = at = 0
            held = None
        else:
            cycles += 1
            totals["cycles"] += 1
            fault = 0
            if held is not None:
                old_last, old_keep, old_data = held
                if not valid:
                    fault = 1
                else:
                    if (last, keep) != (old_last, old_keep):
                        fault |= 2
                    pairs = zip(old_data.to_bytes(4, "little"), data.to_bytes(4, "little"))
                    if any(a != b and old_keep & (1 << i) for i, (a, b) in enumerate(pairs)):
                        fault |= 4
            if fault:
                events.extend((edge, kind) for kind, bit in MASKS.items() if fault & bit)
                if not first:
                    first, at = fault, cycles
            held = (last, keep, data) if valid and not ready else None
            run = run + 1 if held else 0
            if held:
                stalls += 1
                longest = max(longest, run)
                totals["stalled"] += 1
                totals["longest"] = max(totals["longest"], run)
            elif valid:
                beats += 1
                packets += last
                size += keep.bit_count()
                totals["beats"] += 1
                totals["packets"] += last
                totals["bytes"] += keep.bit_count()
        samples.append((cycles, beats, packets, size, stalls, longest, first, at, 0))
    return samples, events, totals


def verify_samples(label, path, expected):
    lines = path.read_text().splitlines()
    if len(lines) != len(expected):
        raise ValueError(f"{label} sampled {len(lines)} of {len(expected)} edges")
    for edge, (line, values) in enumerate(zip(lines, expected), 1):
        tokens = line.split()
        if len(tokens) != len(FIELDS):
            raise ValueError(f"{label} malformed sample at edge {edge}")
        for name, token, value in zip(FIELDS, tokens, values):
            if token != str(value):
                raise ValueError(f"{label} edge {edge} {name} expected {value}, got {token}")


def verify_dump(label, root, count, events, totals):
    result = analyze(root/"bus.vcd", clock="bench.clk", reset_n="bench.reset_n",
                     interfaces=["bench"], limit=2*count)
    port, = result["streams"]
    if result["edges"] != count:
        raise ValueError(f"{label} VCD edge count {result['edges']} != {count}")
    actual = [(e["edge"], e["kind"]) for e in port["events"]]
    if actual != events or port["counts"] != Counter(k for _, k in events):
        difference = (Counter(actual) - Counter(events)) or (Counter(events) - Counter(actual))
        raise ValueError(f"{label} event mismatch {list(difference)[:4]}")
    for key, expected in totals.items():
        if port["stats"][key] != expected:
            raise ValueError(f"{label} VCD {key} expected {expected}, got {port['stats'][key]}")


def main():
    tool = shutil.which("verilator") or shutil.which("verilator-cli")
    if not tool or not shutil.which("iverilog") or not shutil.which("vvp"):
        raise SystemExit("Install Verilator and Icarus Verilog including vvp")
    rows = list(vectors())
    samples, events, totals = reference(rows)
    if {s[6] for s in samples} != {0, 1, 2, 4, 6}:
        raise SystemExit("Missing fault mask coverage")
    sources = ["benchmarks/parity/bench.sv", "rtl/axis_monitor.sv"]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run([tool, "--binary", "--trace", "--timing", "--top-module", "bench",
                        "--Mdir", str(root/"obj"), "-j", "3", *sources], check=True, timeout=300)
        subprocess.run(["iverilog", "-g2012", "-s", "bench", "-o", root/"sim", *sources],
                       check=True, timeout=60)
        for label, command in (("Verilator", [root/"obj/Vbench"]), ("Icarus", ["vvp", root/"sim"])):
            work = root/label
            work.mkdir()
            with (work/"stimulus.txt").open("w") as out:
                for row in rows:
                    print(*(f"{n:x}" for n in row), file=out)
            subprocess.run(command, cwd=work, check=True, timeout=60)
            verify_samples(label, work/"samples.txt", samples)
            verify_dump(label, work, len(rows), events, totals)
            print(f"PASS {label} {len(rows)} RTL samples and {len(events)} waveform findings")
        four_state(root)


def four_state(root):
    # X/Z on inactive bytes must be ignored. Active unknown bytes interrupt checking.
    work = root/"four-state"
    work.mkdir()
    (work/"stimulus.txt").write_text("""0 0 0 0 0 0
1 1 0 0 1 xxxxxx2a
1 1 1 0 1 zzzzzz2a
1 1 1 0 1 000000xx
1 1 1 0 1 000000zz
0 0 0 0 0 0
1 1 0 1 1 xxxxxx2a
1 1 1 1 1 zzzzzz2b
""")
    subprocess.run(["vvp", root/"sim"], cwd=work, check=True, timeout=60)
    verify_dump("Icarus X/Z", work, 8, [(4,"unknown"), (5,"unknown"), (8,"payload")],
                dict(beats=2, stalled=2, unknown=2, packets=1))
    print("PASS Icarus active and masked X/Z, reset recovery and enabled-byte corruption")


if __name__ == "__main__":
    main()
