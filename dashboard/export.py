"""Build a standalone HTML report with only validated numeric data."""
import argparse
import json
from pathlib import Path
from run import HERE, read_tail


def export(source, destination, simulated=False):
    tail = read_tail(source)
    if tail["partial"]:
        raise ValueError("Finish writing the final JSONL line before exporting")
    if not tail["rows"]:
        raise ValueError("No complete samples available")
    data = json.dumps(tail["rows"], separators=(",", ":"), allow_nan=False)
    page = (HERE / "index.html").read_text(encoding="utf-8")
    marker = "const recording=null;"
    if page.count(marker)!=1:
        raise ValueError("Missing recording marker")
    page = page.replace(marker, "const recording="+data+";")
    if simulated:
        page = page.replace("SAVED RECORDING", "SIMULATION REPLAY")
    with destination.open("x", encoding="utf-8") as f:
        f.write(page)
    return len(tail["rows"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--simulated", action="store_true")
    args = parser.parse_args()
    print("Snapshots exported:", export(args.source, args.destination, args.simulated))
