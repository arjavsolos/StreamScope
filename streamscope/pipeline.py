"""Compare ordered, transparent AXI stream stages in one capture."""
import json
import sqlite3
from contextlib import closing
from itertools import islice, zip_longest
from .diagnosis import explain
from .verdict import classify

FIELDS = ("data", "keep", "strb", "last", "tid", "dest", "user")


def rows(db, name):
    cursor = db.execute("SELECT beat,packet,edge,tick,wait,data,keep,strb,last,tid,dest,user "
                        "FROM beats WHERE stream=? ORDER BY beat", (name,))
    for row in cursor:
        yield row


def evidence(row):
    if row is None:
        return None
    return dict(beat=row[0], packet=row[1], edge=row[2], tick=int(row[3]), wait=row[4],
                **dict(zip(FIELDS, row[5:])))


def byte_changes(expected, actual):
    """Compare only data lanes enabled on both accepted transfers."""
    if any(row[key] is None for row in (expected, actual) for key in ("data", "keep", "strb")):
        return []
    left, right = (int(row["data"], 0) for row in (expected, actual))
    masks = [int(row[key], 0) for row in (expected, actual) for key in ("keep", "strb")]
    if min(left, right, *masks) < 0:
        raise ValueError("Negative pipeline data or byte mask")
    common = masks[0] & masks[1] & masks[2] & masks[3]
    changes = []
    while common:
        bit = common & -common
        lane = bit.bit_length() - 1
        before, after = (word >> (8 * lane) & 255 for word in (left, right))
        if before != after:
            changes.append(dict(lane=lane, expected=before, actual=after))
        common ^= bit
    return changes


def diagnose(a, b, left, right, previous, boundary):
    if a is None:
        return ("possible duplicate" if previous == b[5:] else "extra output"), None
    if b is None:
        return "unmatched input at capture end", None
    if a[5:] == b[5:]:
        return "output precedes input", None

    def preview(first, rows):
        result = [first]
        for row in islice(rows, 3):
            if boundary and row[2] >= boundary[0]:
                break
            result.append(row)
        return result

    inputs, outputs = preview(a, left), preview(b, right)
    x, y = ([row[5:] for row in seq] for seq in (inputs, outputs))

    def aligns(u, v):
        n = min(len(u)-1, len(v))
        return n > 0 and u[1:n+1] == v[:n]

    missing, extra = aligns(x, y), aligns(y, x)
    common = min(len(x), len(y))
    # Require at least one subsequent match and feasible acceptance times.
    if (common >= 3 and x[:2] == y[1::-1] and x[2:common] == y[2:common]
            and inputs[1][2] <= b[2]
            and all(inputs[i][2] <= outputs[i][2] for i in range(2, common))):
        if missing or extra:
            return "ambiguous shift", None
        return "possible adjacent swap", dict(
            second_input=evidence(inputs[1]), second_output=evidence(outputs[1]),
            following_matches=common-2)
    if missing and extra:
        return "ambiguous shift", None
    if missing:
        return "possible dropped beat", None
    if extra:
        return ("possible duplicate" if previous == y[0] else "possible inserted beat"), None
    return "changed beat or alignment loss", None


def compare(db, source, sink, budget):
    left, right = rows(db, source), rows(db, sink)
    result = dict(source=source, sink=sink, matched=0, max_latency=None, issue=None)
    boundaries = iter(db.execute(
        "SELECT edge, reason FROM boundaries WHERE stream IN (?,?) ORDER BY edge", (source, sink)))
    boundary = next(boundaries, None)
    previous = None
    for a, b in zip_longest(left, right):
        swap = None
        while a and boundary and boundary[0] < a[2]:
            previous = None
            boundary = next(boundaries, None)
        if a and b and boundary and boundary[0] <= b[2]:
            reason = f"Interrupted by {boundary[1]} at edge {boundary[0]}"
        elif a is None or b is None or a[5:] != b[5:] or b[2] < a[2]:
            reason, swap = diagnose(a, b, left, right, previous, boundary)
        else:
            delay = b[2] - a[2]
            result["max_latency"] = max(result["max_latency"] or 0, delay)
            if budget is None or delay <= budget:
                previous = a[5:]
                result["matched"] += 1
                continue
            reason = "latency exceeded"
        result["issue"] = dict(reason=reason, expected=evidence(a), actual=evidence(b))
        if swap:
            result["issue"]["swap"] = swap
        result["issue"]["hint"] = explain(result["issue"])
        if a and b:
            result["issue"]["changed"] = [k for k, u, v in zip(FIELDS, a[5:], b[5:]) if u != v]
            issue = result["issue"]
            if "data" in issue["changed"]:
                issue["bytes"] = byte_changes(issue["expected"], issue["actual"])
        break
    return result


def link_verdict(link):
    if not link["issue"]:
        return "PASS"
    reason = link["issue"]["reason"]
    return "INCONCLUSIVE" if reason.startswith(("Interrupted by", "unmatched input")) else "FAIL"


def localize(links):
    """Prioritize confirmed failures, then earliest beat and upstream link."""
    candidates = [(link_verdict(link) != "FAIL", link["matched"], i)
                  for i, link in enumerate(links) if link["issue"]]
    if not candidates:
        return None
    _, matched, index = min(candidates)
    link = links[index]
    return dict(index=index, source=link["source"], sink=link["sink"],
                beat=matched+1, verdict=link_verdict(link), reason=link["issue"]["reason"])


def trace_beat(db, links, focus):
    """Look up the same ordinal across stages without assuming alignment."""
    if focus is None:
        return []
    trace = []
    for name in [links[0]["source"], *(link["sink"] for link in links)]:
        row = db.execute(
            "SELECT beat,packet,edge,tick,wait,data,keep,strb,last,tid,dest,user "
            "FROM beats WHERE stream=? AND beat=?", (name, focus["beat"])).fetchone()
        trace.append(dict(stage=name, transfer=evidence(row)))
    return trace


def matching_stages(db, links, focus, trace):
    """Bound same-ordinal agreement on either side of a content difference."""
    if not focus or focus["verdict"] != "FAIL":
        return None
    index = focus["index"]
    issue = links[index]["issue"]
    if not issue.get("changed") or issue["actual"]["edge"] < issue["expected"]["edge"]:
        return None

    def observed(i):
        item = trace[i]
        row = item["transfer"]
        return row is not None and not db.execute(
            "SELECT 1 FROM boundaries WHERE stream=? AND edge<=? AND reason='unknown' LIMIT 1",
            (item["stage"], row["edge"])).fetchone()

    left, right = index, index + 1
    if not observed(left) or not observed(right):
        return None
    # A matching prefix proves every checked field agreed up to this ordinal.
    # Never resume after an earlier mismatch, interruption or latency violation.
    beat = focus["beat"]
    while left and links[left-1]["matched"] >= beat and observed(left-1):
        left -= 1
    while right < len(links) and links[right]["matched"] >= beat and observed(right+1):
        right += 1
    return dict(input=[item["stage"] for item in trace[left:index+1]],
                output=[item["stage"] for item in trace[index+1:right+1]])


def attach_windows(trace, window):
    """Add at most nine sampled edges per stage, never bridging a capture gap."""
    pins = {}
    for i, (name, key) in enumerate(window["signals"], 2):
        pins.setdefault(name, {})[key] = i
    for item in trace:
        transfer = item["transfer"]
        if not transfer:
            continue
        offset = transfer["edge"] - window["start"]
        if not 0 <= offset < len(window["rows"]):
            item["samples"] = []
            continue
        indices = pins[item["stage"]]
        item["samples"] = [
            dict(edge=window["start"]+i, reset=row[1],
                 **{key: row[column] for key, column in indices.items()})
            for i in range(max(0, offset-4), min(len(window["rows"]), offset+5))
            for row in [window["rows"][i]]
        ]


def outcome(links, findings):
    states = {link_verdict(link) for link in links}
    return classify({k:n for group in findings.values() for k,n in group.items()},
                    "INCONCLUSIVE" in states, "FAIL" in states)


def render(db, links, findings, args, focus, trace):
    from pathlib import Path

    panels = []
    for link in links:
        issue = link["issue"] or {}
        context = {}
        for side, name in (("expected", link["source"]), ("actual", link["sink"])):
            transfer = issue.get(side)
            center = transfer["beat"] if transfer else max(1, link["matched"])
            cursor = db.execute(
                "SELECT beat,packet,edge,tick,wait,data,keep,strb,last,tid,dest,user "
                "FROM beats WHERE stream=? AND beat BETWEEN ? AND ? ORDER BY beat",
                (name, center-2, center+2))
            context[side] = [evidence(row) for row in cursor]
        panels.append(dict(link, context=context, verdict=link_verdict(link)))

    def safe(value):
        if isinstance(value, dict):
            return {key: safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [safe(item) for item in value]
        return str(value) if isinstance(value, int) and abs(value) >= 2**53 else value

    report = dict(focus=focus, trace=trace, verdict=outcome(links, findings), links=panels, findings=findings, strict=args.strict, budget=args.max_latency)
    data = json.dumps(safe(report)).replace("<", r"\u003c")
    template = Path(__file__).with_name("pipeline.html").read_text(encoding="utf-8")
    with args.html.open("x", encoding="utf-8") as output:
        output.write(template.replace("/*REPORT*/", data))


def inspect_path(args, window=None):
    names = args.stages
    if len(names) < 2 or len(set(names)) != len(names):
        raise ValueError("Supply at least two distinct stages without repeats")
    if args.max_latency is not None and args.max_latency < 0:
        raise ValueError("Latency must be nonnegative")
    with closing(sqlite3.connect(args.database.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"interfaces", "boundaries"} <= tables:
            raise ValueError("Rebuild the database with analyze --db to record reset boundaries")
        if "aliases" in tables:
            aliases = dict(db.execute("SELECT stream, canonical FROM aliases"))
            seen = {}
            for stage in names:
                primary = aliases.get(stage, stage)
                if primary in seen:
                    raise ValueError(f"{seen[primary]} and {stage} are aliases of the same stream")
                seen[primary] = stage
        metadata = {}
        for name in names:
            metadata[name] = db.execute("SELECT width,pending FROM interfaces WHERE stream=?", (name,)).fetchone()
            if not metadata[name]:
                raise ValueError(f"Missing interface metadata for {name}")
            if not db.execute("SELECT 1 FROM beats WHERE stream=? LIMIT 1", (name,)).fetchone():
                raise ValueError(f"No accepted transfers for {name}")
        if len({row[0] for row in metadata.values()}) != 1:
            raise ValueError("Pipeline requires equal widths. Use analyze --track for width conversion.")
        findings = {}
        if args.strict:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='findings'").fetchone():
                raise ValueError("Rebuild the database with analyze --db to record findings")
            for name in names:
                row = db.execute("SELECT counts FROM findings WHERE stream=?", (name,)).fetchone()
                if not row:
                    raise ValueError(f"Missing findings for {name}")
                counts = json.loads(row[0])
                if metadata[name][1]:
                    counts["pending"] = 1
                if counts:
                    findings[name] = counts
        links = [compare(db, a, b, args.max_latency) for a, b in zip(names, names[1:])]
        focus = localize(links)
        trace = trace_beat(db, links, focus)
        if focus:
            focus["matching_stages"] = matching_stages(db, links, focus, trace)
        if window is not None:
            attach_windows(trace, window)
        if args.html:
            render(db, links, findings, args, focus, trace)
    return dict(focus=focus, trace=trace, links=links, findings=findings,
                verdict=outcome(links, findings), passed=focus is None and not findings)


def run(args):
    report = inspect_path(args)
    focus, links, findings = report["focus"], report["links"], report["findings"]
    first = links[focus["index"]] if focus else None
    passed = report["passed"]
    if args.json:
        print(json.dumps(report))
    else:
        print(outcome(links, findings))
        for link in links:
            print(link["source"], "->", link["sink"], link["matched"], "matched, peak latency",
                  link["max_latency"], "cycles")
            if link["issue"]:
                issue = link["issue"]
                print("  Inspect first" if link is first else "  Also observed", link_verdict(link), issue["reason"])
                print("   ", issue["hint"])
                if link is first and focus["matching_stages"]:
                    print("    Matching stages at accepted beat", focus["beat"])
                    for side, stages in focus["matching_stages"].items():
                        print("     ", side, " → ".join(stages))
                for side in ("expected", "actual"):
                    row = issue[side]
                    if row:
                        fields = issue.get("changed") or ["data"]
                        print("   ", side, "beat", row["beat"], "packet", row["packet"],
                              "edge", row["edge"], "tick", row["tick"],
                              *(f"{key}={row[key]}" for key in fields))
        for name, counts in findings.items():
            print("Interface findings", name, counts)
    return int(not passed)
