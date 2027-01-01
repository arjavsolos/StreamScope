"""Compare captures by accepted beat order, independently of timing."""
import json
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

from .analyze import analyze
from .verdict import verdict
from .pipeline import FIELDS, byte_changes, evidence, rows
from .transactions import protocol_window, record


def bit_changes(changes):
    """Absolute TDATA indices from bytes enabled in both captures."""
    bits = {"rising": [], "falling": []}
    for change in changes:
        before, after = change["expected"], change["actual"]
        for offset in range(8):
            mask = 1 << offset
            if (before ^ after) & mask:
                direction = "rising" if after & mask else "falling"
                bits[direction].append(8 * change["lane"] + offset)
    return bits


def neighbors(db, name, beat, center, radius):
    """Read bounded ordinal neighbors within the same uninterrupted segment."""
    edge = center["edge"] if center else db.execute("SELECT edges FROM capture").fetchone()[0]
    lower = db.execute("SELECT max(edge) FROM boundaries WHERE stream=? AND edge<=?",
                       (name, edge)).fetchone()[0] or 0
    upper = db.execute("SELECT min(edge) FROM boundaries WHERE stream=? AND edge>?",
                       (name, edge)).fetchone()[0]
    result = dict(before=[], after=[])
    cursor = db.execute(
        "SELECT beat,packet,edge,tick,wait,data,keep,strb,last,tid,dest,user "
        "FROM beats WHERE stream=? AND beat BETWEEN ? AND ? ORDER BY beat",
        (name, max(1, beat-radius), beat+radius))
    for row in cursor:
        if row[0] == beat or row[2] <= lower or (upper is not None and row[2] >= upper):
            continue
        result["before" if row[0] < beat else "after"].append(evidence(row))
    return result


def compare_port(name, old, new, left, right, strict, context=2, max_drift=None):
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
    excess = {}
    for kind in growth:
        # Counts alone cannot identify which individual event is new.
        row = right.execute(
            "SELECT edge,tick,detail FROM protocol WHERE stream=? AND kind=? "
            "ORDER BY edge LIMIT 1 OFFSET ?", (name, kind, old["counts"].get(kind, 0))
        ).fetchone()
        if row:
            excess[kind] = dict(edge=row[0], tick=int(row[1]), detail=row[2])
    rates = [p["performance"]["data_bytes_per_cycle"] for p in (old,new)]
    waits = [a["longest"], b["longest"]]
    traffic = {}
    for side, port in (("baseline", old), ("current", new)):
        stats, perf = port["stats"], port["performance"]
        start = perf["longest_stall_start"]
        traffic[side] = dict(active_cycles=stats["cycles"], data_bytes=perf["data_bytes"],
                             stalled=stats["stalled"], ready_without_valid=perf["ready_without_valid"],
                             peak_edges=[start, start + stats["longest"] - 1] if start else None)
    timing = mismatch = breach = None
    drift_limit = 0 if strict else max_drift
    resets = iter(left.execute(
        "SELECT edge FROM boundaries WHERE stream=? AND reason='reset' ORDER BY edge", (name,)))
    boundary = next(resets, None)
    previous_packet = [None, None]
    packet_beats = [0, 0]
    for x, y in zip_longest(rows(left, name), rows(right, name)):
        for i, row in enumerate((x, y)):
            if row and row[1] is not None:
                packet_beats[i] = packet_beats[i] + 1 if previous_packet[i] == row[1] else 1
                previous_packet[i] = row[1]
        if x and y and timing is None and (x[2], x[4]) != (y[2], y[4]):
            timing = dict(beat=x[0], edges=[x[2],y[2]], waits=[x[4],y[4]])
        if x and y and drift_limit is not None and breach is None:
            drift = max(abs(x[2]-y[2]), abs(x[4]-y[4]))
            if drift > drift_limit:
                breach = dict(beat=x[0], edges=[x[2], y[2]], waits=[x[4], y[4]], limit=drift_limit)
        if x and y:
            while boundary and boundary[0] < min(x[2], y[2]):
                boundary = next(resets, None)
            if boundary and boundary[0] < max(x[2], y[2]):
                # Different reset intervals cannot be paired, even for identical words.
                mismatch = dict(fields=["reset interval"], reset_edge=boundary[0],
                                baseline=evidence(x), current=evidence(y))
                break
        if x is None or y is None or x[5:] != y[5:]:
            fields = ([k for k,u,v in zip(FIELDS, x[5:], y[5:]) if u != v]
                      if x and y else ["transfer count"])
            mismatch = dict(fields=fields, baseline=evidence(x), current=evidence(y))
            for i, side in enumerate(("baseline", "current")):
                if mismatch[side] and packet_beats[i]:
                    mismatch[side]["packet_beat"] = packet_beats[i]
            break
    incomplete_reasons = {}
    for side, port in (("baseline", old), ("current", new)):
        stats = port["stats"]
        conditions = {"open packet": port["open_packet"], "pending offer": port["pending"],
                      "unknown samples": stats["unknown"], "no transfers": not stats["beats"]}
        incomplete_reasons[side] = [key for key, active in conditions.items() if active]
    incomplete = any(incomplete_reasons.values())
    gates = {"incomplete": incomplete, "finding_growth": growth, "transfer_mismatch": mismatch,
             "throughput_drop": rates[1] < rates[0], "stall_growth": waits[1] > waits[0],
             "timing_change": breach}
    reasons = [key for key, triggered in gates.items() if triggered]
    # An interrupted capture can lose a transaction and shift every later ordinal.
    gaps = [db.execute("SELECT min(edge) FROM boundaries WHERE stream=? AND reason='unknown'",
                       (name,)).fetchone()[0] for db in (left, right)]

    def before_gaps(edges):
        return all(gap is None or (edge is not None and edge < gap)
                   for gap, edge in zip(gaps, edges))

    if mismatch:
        baseline, current = mismatch["baseline"], mismatch["current"]
        mismatch["confirmed"] = before_gaps([baseline and baseline["edge"],
                                             current and current["edge"]])
        if baseline and current and mismatch["confirmed"] and "reset_edge" not in mismatch:
            mismatch["protocol"] = {
                "baseline": protocol_window(left, name, baseline),
                "current": protocol_window(right, name, current),
            }
        if context:
            beat = (baseline or current)["beat"]
            mismatch["context"] = {
                "baseline": neighbors(left, name, beat, baseline, context),
                "current": neighbors(right, name, beat, current, context),
            }
        if baseline and current and "data" in mismatch["fields"]:
            mismatch["bytes"] = byte_changes(baseline, current)
            if mismatch["confirmed"]:
                mismatch["changed_bits"] = bit_changes(mismatch["bytes"])
    confirmed = bool((mismatch and mismatch["confirmed"])
                     or (breach and before_gaps(breach["edges"]))
                     or any(k != "unknown" for k in growth))
    return dict(name=name, passed=not reasons, reasons=reasons, incomplete=incomplete, confirmed=confirmed,
                incomplete_reasons=incomplete_reasons, traffic=traffic,
                beats=[a["beats"],b["beats"]], bytes_per_cycle=rates, peak_stall=waits,
                increased_findings=growth, first_excess=excess,
                 first_timing_change=timing, timing_breach=breach, first_mismatch=mismatch)


def first_divergence(results):
    """Earliest confirmed paired transfer mismatch, including simultaneous sites."""
    first = None
    for port in results:
        issue = port.get("first_mismatch")
        if not issue or "reset_edge" in issue or not issue["confirmed"] or not issue["baseline"] or not issue["current"]:
            continue
        edge = issue["current"]["edge"]
        if first is None or edge < first["edge"]:
            first = dict(edge=edge, sites=[])
        if edge == first["edge"]:
            first["sites"].append(dict(name=port["name"], **issue))
    return first


def run(args):
    outputs = [p for p in (args.html, args.junit) if p is not None]
    if len({p.resolve() for p in outputs}) != len(outputs) or any(p.exists() for p in outputs):
        raise ValueError("Choose distinct new output files for comparison reports")
    if args.max_drift is not None and args.max_drift < 0:
        raise ValueError("--max-drift must be nonnegative")
    if not 0 <= args.context <= 32:
        raise ValueError("--context must be between 0 and 32")
    mapping = json.loads(args.map.read_text(encoding="utf-8")) if args.map else None

    def capture(path, writer):
        result = analyze(path, writer=writer, interfaces=args.interface, mapping=mapping,
                         clock=args.clock, reset_high=args.reset_high, reset_n=args.reset_n,
                         no_reset=args.no_reset, limit=0, vhdl_states=args.vhdl_states)
        return {p["name"]: p for p in result["streams"]}

    with TemporaryDirectory() as tmp, record(Path(tmp)/"a.db", indexes=False) as left, \
            record(Path(tmp)/"b.db", indexes=False) as right:
        old = capture(args.baseline, left)
        new = capture(args.current, right)
        results = [compare_port(name, old.get(name), new.get(name), left.db, right.db,
                                args.strict_timing, args.context, args.max_drift) for name in sorted(old.keys() | new.keys())]
    for port in results:
        if "error" in port:
            port["reasons"] = ["comparison_error"]
        failed = not port["passed"] and (port.get("confirmed") or not port.get("incomplete"))
        port["verdict"] = verdict(failed, not port["passed"])
    passed = all(p["passed"] for p in results)
    status = verdict(any(p["verdict"] == "FAIL" for p in results), not passed)
    first = first_divergence(results)
    report = dict(passed=passed, verdict=status, streams=results, first_divergence=first)
    if args.junit:
        from .diff_reports import junit_report, save
        save(args.junit, junit_report(report))
    if args.html:
        from .diff_reports import html_report, save
        save(args.html, html_report(report))
    if args.json:
        print(json.dumps(report))
    else:
        if first:
            print("First confirmed paired transfer mismatch at current edge", first["edge"])
            for site in first["sites"]:
                print(" ", site["name"], "beat", site["current"]["beat"],
                      "baseline edge", site["baseline"]["edge"], "fields", ", ".join(site["fields"]))
                for change in site.get("bytes", []):
                    print(f"    lane {change['lane']}: 0x{change['expected']:02x} → "
                          f"0x{change['actual']:02x} (XOR 0x{change['expected'] ^ change['actual']:02x})")

        for p in results:
            print(p["verdict"], p["name"])
            if p["reasons"]:
                print("  Gates", ", ".join(p["reasons"]))
            if "error" in p:
                print(" ", p["error"])
                continue
            for key in ("beats", "bytes_per_cycle", "peak_stall"):
                before, after = p[key]
                print(" ", key.replace("_"," "), before, "→", after)
            if {"throughput_drop", "stall_growth"}.intersection(p["reasons"]):
                for side, counts in p["traffic"].items():
                    print(" ", side, counts["data_bytes"], "data bytes in", counts["active_cycles"],
                          "active cycles · stalled", counts["stalled"],
                          "· ready without valid", counts["ready_without_valid"])
                    if counts["peak_edges"]:
                        print("    Peak stall edges", *counts["peak_edges"])
            if p["incomplete"]:
                for side, reasons in p["incomplete_reasons"].items():
                    if reasons:
                        print("  Incomplete", side, "·", ", ".join(reasons))
            for kind, count in p["increased_findings"].items():
                print(f"  {kind} findings +{count}")
                event = p["first_excess"].get(kind)
                if event:
                    print("    Count exceeded baseline at edge", event["edge"],
                          "tick", event["tick"], event["detail"])
            timing = p["first_timing_change"]
            if timing:
                print("  First timing change at beat", timing["beat"],
                      "edges", timing["edges"], "wait cycles", timing["waits"])
            if p["timing_breach"]:
                breach = p["timing_breach"]
                print("  Timing budget exceeded at beat", breach["beat"], "limit", breach["limit"],
                      "edges", breach["edges"], "wait cycles", breach["waits"])
            issue = p["first_mismatch"]
            if issue:
                print("  First mismatch in" if issue["confirmed"] else "  Uncertain alignment in",
                      ", ".join(issue["fields"]))
                if "reset_edge" in issue:
                    print("   Transfer ordinals cross reset at edge", issue["reset_edge"])
                if "changed_bits" in issue:
                    bits = issue["changed_bits"]
                    if not any(bits.values()):
                        print("   No differing bits in jointly enabled data lanes")
                    for direction, label in (("rising", "0 → 1"), ("falling", "1 → 0")):
                        indices = bits[direction]
                        if indices:
                            more = f" (+{len(indices)-16} more)" if len(indices) > 16 else ""
                            print(f"   TDATA {label}: " + ", ".join(map(str, indices[:16])) + more)
                for side in ("baseline", "current"):
                    row = issue[side]
                    if row is None:
                        print("   ", side, "no corresponding beat")
                    else:
                        print("   ", side, "beat", row["beat"], "edge", row["edge"],
                              "tick", row["tick"], *(f"{k}={row[k]}" for k in issue["fields"] if k in row))
                        if "packet_beat" in row:
                            print("      Captured packet", row["packet"], "beat", row["packet_beat"])
                    if "protocol" in issue:
                        window = issue["protocol"][side]
                        for event in window["findings"]:
                            print("     protocol", event["kind"], "at edge", event["edge"],
                                  "tick", event["tick"], event["detail"])
                        if window["truncated"]:
                            print("     Additional protocol findings omitted")
                    if "context" in issue:
                        for direction, nearby in issue["context"][side].items():
                            for item in nearby:
                                print("     ", direction, "beat", item["beat"], "edge", item["edge"],
                                      "data", item["data"], "LAST", item["last"], "wait", item["wait"])
    return int(not passed)
