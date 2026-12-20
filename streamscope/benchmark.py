"""Run a deterministic, bounded-history stress test on temporary VCD files."""
import argparse
from pathlib import Path
import tempfile
import time
from .analyze import analyze
from .examples import inject, write_vcd


def benchmark(trials):
    if trials <= 0 or trials % 16:
        raise ValueError("Trials per case must be a positive multiple of 16")
    with tempfile.TemporaryDirectory() as tmp:
        for clean in (True, False):
            path = Path(tmp)/"stress.vcd"
            write_vcd(path,inject(trials,clean))
            begin = time.monotonic()
            report = analyze(path,limit=8)
            elapsed = time.monotonic()-begin
            port = report["streams"][0]
            counts = {} if clean else dict(withdrawn=trials//4,control=trials//2,payload=trials//4)
            if (report["edges"]!=2*trials or port["stats"]["stalled"]!=trials or
                    port["counts"]!=counts or port["stats"]["beats"]!=trials-counts.get("withdrawn",0)
                    or len(port["events"])!=(0 if clean else 8)):
                raise RuntimeError(f"Unexpected result {port['counts']} {port['stats']}")
            print("PASS", "clean" if clean else "injected",report["edges"],"edges",
                  path.stat().st_size,"bytes",f"{elapsed:.2f}s",counts,flush=True)
            path.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials",type=int,default=128)
    benchmark(parser.parse_args().trials)
