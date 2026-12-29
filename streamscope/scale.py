"""Measure one synthetic VCD scan per process. No third-party dependencies."""
import argparse
import json
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

from .analyze import analyze
from .examples import HEADER


def generate(path, target, background, *, packed=False, partial=False):
    header = HEADER
    if partial and background:
        raise ValueError("Select either fabric or partial")
    keep = "1111"
    if partial:
        header = header.replace("32 c m_axis_tdata [31:0]", "512 c m_axis_tdata [511:0]")
        header = header.replace("4 d m_axis_tkeep [3:0]", "64 d m_axis_tkeep [63:0]")
        keep = "1" * 63
    separator = " " if packed else "\n"
    patterns = ["", ""]
    if background:
        header = header.replace("$upscope", "$var wire 8192 z fabric $end\n$upscope")
        patterns = ["b"+bits*4096+" z " for bits in ("01", "10")]
    with path.open("xb") as out:
        out.write(header.encode("ascii"))
        pairs = 0
        while True:
            tick = pairs*20
            word = pairs & 0xffffffff
            final = out.tell() >= target
            out.write((f"#{tick} 0! 1R 1a 0b b{word:032b} c b{keep} d 0e {patterns[0]}"
                       f"#{tick+5} 1!{separator}"
                       f"#{tick+10} 0! 1b b{word ^ int(final):032b} c {patterns[1]}"
                       f"#{tick+15} 1!{separator}").encode("ascii"))
            pairs += 1
            if final:
                return pairs


def peak_mib():
    if sys.platform != "linux" and sys.platform != "darwin":
        return None
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 if sys.platform == "linux" else 1048576)


def measure(mb, background, directory=None, *, packed=False, partial=False):
    target = mb * 1_000_000
    if mb < 1:
        raise ValueError("Choose a positive size in MB")
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        if shutil.disk_usage(tmp).free < target + 100_000_000:
            raise ValueError("Insufficient free space for the capture and 100 MB reserve")
        path = Path(tmp)/"scale.vcd"
        pairs = generate(path, target, background, packed=packed, partial=partial)
        size = path.stat().st_size
        start = time.perf_counter()
        result = analyze(path, limit=1)
        elapsed = time.perf_counter()-start
        port, = result["streams"]
        stats = port["stats"]
        if (result["edges"] != pairs*2 or stats["beats"] != pairs or
                stats["stalled"] != pairs or stats["bytes"] != pairs*(63 if partial else 4) or
                port["counts"] != {"payload":1} or port["events"][0]["edge"] != pairs*2):
            raise RuntimeError(f"Unexpected analysis result {port}")
        return dict(python=platform.python_version(), platform=sys.platform,
                    workload="fabric" if background else "partial" if partial else "dense",
                    packed=packed, bytes=size,
                    edges=pairs*2, transfers=pairs, fault_edge=port["events"][0]["edge"],
                    seconds=round(elapsed,3), MB_s=round(size/elapsed/1e6,2),
                    edges_s=round(pairs*2/elapsed), peak_process_MiB=peak_mib())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mb", type=int, default=100)
    cli.add_argument("--fabric", action="store_true", help="Toggle an unselected 8192-bit bus each cycle")
    cli.add_argument("--partial", action="store_true", help="Enable 63 lanes of a 512-bit stream")
    cli.add_argument("--packed", action="store_true", help="Put all value changes on one line")
    cli.add_argument("--directory", type=Path, help="Parent for temporary files")
    args = cli.parse_args()
    try:
        print(json.dumps(measure(args.mb, args.fabric, args.directory, packed=args.packed, partial=args.partial)))
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
