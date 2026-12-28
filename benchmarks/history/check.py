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
    if scenario == "keep":
        ok = (link["unit"] == "bytes" and sink["stats"]["beats"] == 4
              and not sink["counts"])
        if version == "after":
            ok = (ok and not problem and link["matched"] == 8 and link["pending"] == 0
                  and link["matched_packets"] == 1 and sink["stats"]["bytes"] == 8)
        else:
            ok = (ok and problem and problem["reason"].startswith("Packet length mismatch")
                  and problem["edge"] == 13 and problem["output_keep"] == 0
                  and problem["expected"] == 0x41 and problem["actual"] == "TLAST"
                  and problem["byte_offset"] == 0 and sink["stats"]["bytes"] == 0)
    elif version == "after":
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



def check_diff(project, scenario):
    """Compare the same sink across revisions, independently of path tracking."""
    def capture(version):
        return Path("build/history") / f"{project}-{version}" / f"{scenario}.vcd"

    baseline = capture("after")
    for current in (baseline, capture("before")):
        result = subprocess.run([
            sys.executable, "-m", "streamscope", "diff", str(baseline), str(current),
            "--clock", "bench.clk", "--reset-high", "bench.rst",
            "--interface", SINK, "--json", "--context", "0"
        ], stdout=subprocess.PIPE, timeout=30)
        faulty = current != baseline
        if result.returncode != int(faulty):
            raise RuntimeError(f"{current}: unexpected diff exit {result.returncode}")
        report = json.loads(result.stdout)
        stream, = report["streams"]
        first = report["first_divergence"]
        issue = stream["first_mismatch"]
        growth = stream["increased_findings"]
        if not faulty:
            ok = report["verdict"] == "PASS" and not growth and not first and not issue
        elif scenario == "pause":
            # A withdrawn offer can leave every accepted transfer unchanged.
            ok = (report["verdict"] == "FAIL" and growth == {"withdrawn": 1}
                  and stream["beats"] == [8, 8] and first is None and issue is None)
        else:
            edge = {"empty": 6, "full": 10, "keep": 7}[scenario]
            ok = (report["verdict"] == "FAIL" and first and first["edge"] == edge
                  and first["sites"] == [dict(name=SINK, **issue)] and issue["confirmed"]
                  and issue["current"]["beat"] == 1
                  and not issue["protocol"]["baseline"]["findings"])
            if ok:
                events = issue["protocol"]["current"]["findings"]
                if scenario == "full":
                    ok = (growth == {"payload": 1}
                          and issue["changed_bits"] == {"rising": [2], "falling": []}
                          and [(e["kind"], e["edge"]) for e in events] == [("payload", 10)])
                elif scenario == "keep":
                    # No common enabled lanes, so there is no evidence of a bit flip.
                    ok = (not growth and not events and "keep" in issue["fields"]
                          and issue["changed_bits"] == {"rising": [], "falling": []})
                else:
                    ok = not growth and not events and issue["fields"] == ["data"]
        if not ok:
            raise RuntimeError(f"{current}: incorrect diff evidence {report}")
        print(f"PASS diff {current}", flush=True)


if __name__ == "__main__":
    for name, case in (("pulp", "empty"), ("pulp", "full"), ("axis", "pause"),
                       ("adapter", "keep")):
        for revision in ("before", "after"):
            check(name, revision, case)
        check_diff(name, case)
