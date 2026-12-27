"""Require the known symptom before each upstream fix and a complete drain after."""
import json
import subprocess
import sys
from pathlib import Path

SOURCE, SINK = "bench.s_axis", "bench.m_axis"


def check(project, version, scenario):
    wave = Path("build/history") / f"{project}-{version}" / f"{scenario}.vcd"
    output = wave.with_suffix(".json")
    output.unlink(missing_ok=True)
    result = subprocess.run([
        sys.executable, "-m", "streamscope", "analyze", str(wave),
        "--clock", "bench.clk", "--reset-high", "bench.rst",
        "--interface", SOURCE, "--interface", SINK, "--track", SOURCE, SINK,
        "--strict", "--require-drained", "--no-html", "--json", str(output)
    ], timeout=30)
    if result.returncode != int(version == "before"):
        raise RuntimeError(f"{wave}: unexpected CLI exit {result.returncode}")
    report = json.loads(output.read_text(encoding="utf-8"))
    link, = report["paths"]
    streams = {s["name"]: s for s in report["streams"]}
    source, sink = streams[SOURCE], streams[SINK]
    problem = link["first_problem"]
    if source["counts"] or source["stats"]["beats"] != 8:
        raise RuntimeError(f"{wave}: invalid stimulus {source}")
    if version == "after":
        ok = (not problem and link["matched"] == 8 and link["pending"] == 0
              and sink["stats"]["beats"] == 8 and not sink["counts"])
    elif scenario == "empty":
        ok = (problem and problem["reason"] == "Output with no observed input"
              and problem["edge"] == 6 and not sink["counts"])
    elif scenario == "full":
        ok = (problem and problem["reason"] == "First unequal beat"
              and problem["edge"] == 10 and problem["expected"]["tdata"] == 0x41
              and problem["actual"]["tdata"] == 0x45 and sink["counts"] == {"payload": 1})
    else:
        ok = (not problem and link["matched"] == 8 and sink["counts"] == {"withdrawn": 1}
              and sink["events"][0]["edge"] == 9)
    if not ok:
        raise RuntimeError(f"{wave}: wrong evidence {link}, {sink['counts']}")
    print(f"PASS {wave}", flush=True)


if __name__ == "__main__":
    for name, case in (("pulp", "empty"), ("pulp", "full"), ("axis", "pause")):
        for revision in ("before", "after"):
            check(name, revision, case)
