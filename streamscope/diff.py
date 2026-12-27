"""Compare captures by accepted beat order, independently of timing."""
import json
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

from .analyze import analyze
from .verdict import verdict
from .pipeline import FIELDS, evidence, rows
from .transactions import record


def compare_port(name, old, new, left, right, strict):
    if not old or not new or old["width"] != new["width"]:
        return dict(name=name, passed=False, error="Interface added, missing or resized")
    if old["signals"] != new["signals"]:
        return dict(name=name, passed=False, error="Signal set or widths changed")
    if old["reset_schedule"] != new["reset_schedule"]:
        return dict(name=name, passed=False, incomplete=True, error="Reset schedule changed")
    a, b = old["stats"], new["stats"]
    if not a["cycles"] or not b["cycles"]:
        return dict(name=name, passed=False, error="Missing active cycles")
    growth = {kind: n-old["counts"].get(kind, 0) for kind, n in new["counts"].items()
              if n > old["counts"].get(kind, 0)}
    rates = [p["performance"]["data_bytes_per_cycle"] for p in (old,new)]
    waits = [a["longest"], b["longest"]]
    timing = mismatch = None
    for x, y in zip_longest(rows(left, name), rows(right, name)):
        if x is None or y is None or x[5:] != y[5:]:
            fields = ([k for k,u,v in zip(FIELDS, x[5:], y[5:]) if u != v]
                      if x and y else ["transfer count"])
            mismatch = dict(fields=fields, baseline=evidence(x), current=evidence(y))
            break
        if timing is None and (x[2], x[4]) != (y[2], y[4]):
            timing = dict(beat=x[0], edges=[x[2],y[2]], waits=[x[4],y[4]])
    incomplete = bool(old["open_packet"] or new["open_packet"] or old["pending"] or new["pending"] or a["unknown"] or b["unknown"] or not a["beats"] or not b["beats"])
    failed = (incomplete or growth or mismatch or rates[1] < rates[0] or
              waits[1] > waits[0] or (strict and timing))
    # An interrupted capture can lose a transaction and shift every later ordinal.
    gaps = [db.execute("SELECT min(edge) FROM boundaries WHERE stream=? AND reason='unknown'",
                       (name,)).fetchone()[0] for db in (left, right)]

    def before_gaps(edges):
        return all(gap is None or (edge is not None and edge < gap)
                   for gap, edge in zip(gaps, edges))

    confirmed = bool((mismatch and before_gaps([mismatch[k] and mismatch[k]["edge"]
                                                for k in ("baseline", "current")]))
                     or (strict and timing and before_gaps(timing["edges"]))
                     or any(k != "unknown" for k in growth))
    return dict(name=name, passed=not failed, incomplete=incomplete, confirmed=confirmed,
                beats=[a["beats"],b["beats"]], bytes_per_cycle=rates, peak_stall=waits,
                increased_findings=growth, first_timing_change=timing, first_mismatch=mismatch)


def run(args):
    mapping = json.loads(args.map.read_text(encoding="utf-8")) if args.map else None

    def capture(path, writer):
        result = analyze(path, writer=writer, interfaces=args.interface, mapping=mapping,
                         clock=args.clock, reset_high=args.reset_high, reset_n=args.reset_n,
                         no_reset=args.no_reset, limit=0)
        return {p["name"]: p for p in result["streams"]}

    with TemporaryDirectory() as tmp, record(Path(tmp)/"a.db") as left, record(Path(tmp)/"b.db") as right:
        old = capture(args.baseline, left)
        new = capture(args.current, right)
        results = [compare_port(name, old.get(name), new.get(name), left.db, right.db,
                                args.strict_timing) for name in sorted(old.keys() | new.keys())]
    passed = all(p["passed"] for p in results)
    status = verdict(any(not p["passed"] and (p.get("confirmed") or not p.get("incomplete")) for p in results), not passed)
    if args.json:
        print(json.dumps(dict(passed=passed, verdict=status, streams=results)))
    else:
        for p in results:
            print("PASS" if p["passed"] else "INCONCLUSIVE" if p.get("incomplete") and not p.get("confirmed") else "FAIL", p["name"])
            if "error" in p:
                print(" ", p["error"])
                continue
            for key in ("beats", "bytes_per_cycle", "peak_stall"):
                before, after = p[key]
                print(" ", key.replace("_"," "), before, "→", after)
            if p["incomplete"]:
                print("  Inconclusive comparison. Unfinished traffic, unknown samples or no accepted transfers.")
            for kind, count in p["increased_findings"].items():
                print(f"  {kind} findings +{count}")
            timing = p["first_timing_change"]
            if timing:
                print("  First timing change at beat", timing["beat"],
                      "edges", timing["edges"], "wait cycles", timing["waits"])
            issue = p["first_mismatch"]
            if issue:
                print("  First mismatch in", ", ".join(issue["fields"]))
                for side in ("baseline", "current"):
                    row = issue[side]
                    if row is None:
                        print("   ", side, "no corresponding beat")
                    else:
                        print("   ", side, "beat", row["beat"], "edge", row["edge"],
                              "tick", row["tick"], *(f"{k}={row[k]}" for k in issue["fields"] if k in row))
    return int(not passed)
