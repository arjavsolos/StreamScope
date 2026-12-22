"""Run from the repository root with python -m benchmarks.parity.check."""
import random
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from streamscope.analyze import analyze
from streamscope.examples import write_vcd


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


def main():
    tool = shutil.which("verilator") or shutil.which("verilator-cli")
    if not tool:
        raise SystemExit("Install Verilator to run parity checks")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        rows = list(vectors())
        wave = root/"bus.vcd"
        write_vcd(wave, rows)
        with (root/"stimulus.txt").open("w") as out:
            for row in rows:
                print(*(f"{n:x}" for n in row), file=out)
        subprocess.run([tool, "--binary", "--timing", "--top-module", "bench",
                        "--Mdir", str(root/"obj"), "-j", "3",
                        "benchmarks/parity/bench.sv", "rtl/axis_monitor.sv"], check=True)
        subprocess.run([root/"obj/Vbench"], cwd=root, check=True)
        masks = {"withdrawn": 1, "control": 2, "payload": 4}
        expected = [0] * (len(rows)//3)
        for event in analyze(wave, limit=len(rows))["streams"][0]["events"]:
            expected[(event["edge"]-1)//3] |= masks[event["kind"]]
        actual = [int(x) for x in (root/"faults.txt").read_text().split()]
        if len(actual) != len(expected) or set(expected) != {0, 1, 2, 4, 6}:
            raise SystemExit("Incomplete coverage")
        for index, (rtl, python) in enumerate(zip(actual, expected)):
            if rtl != python:
                raise SystemExit(f"Trial {index} RTL={rtl} Python={python} {rows[index*3:index*3+3]}")
        print(f"PASS {len(expected)} randomized fault masks")


if __name__ == "__main__":
    main()
