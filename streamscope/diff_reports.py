"""Offline exports for two-capture comparisons."""
from html import escape


def save(path, content):
    """Never overwrite captures or prior evidence."""
    with path.open("x", encoding="utf-8") as target:
        try:
            target.write(content)
            target.flush()
        except OSError:
            target.close()
            path.unlink(missing_ok=True)
            raise


def table(headers, rows):
    def cells(tag, values):
        return "".join(f"<{tag}>{escape(str(v)) if v is not None else '—'}</{tag}>" for v in values)

    body = "".join("<tr>" + cells("td", row) + "</tr>" for row in rows)
    return ('<div class="scroll"><table><thead><tr>' + cells("th", headers)
            + "</tr></thead><tbody>" + body + "</tbody></table></div>")


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#eff4f7;color:#142f44;font:15px/1.55 system-ui}
main{width:min(94%,1080px);margin:30px auto}header,article{border-radius:14px;padding:22px;margin:16px 0}
header{background:#10283a;color:white}small{letter-spacing:.12em;color:#84dece}
article{background:white;border:1px solid #d7e4ea}h1,h2,p{margin:6px 0;overflow-wrap:anywhere}
h2{font-size:19px}b{color:#00635a}.FAIL{color:#a82c19}.INCONCLUSIVE{color:#825000}
.scroll{overflow:auto;margin-top:14px}table{border-collapse:collapse;width:100%;white-space:nowrap}
td,th{text-align:left;padding:8px 12px;border-bottom:1px solid #d7e4ea}
td{font:14px monospace}th{background:#eaf3f5}summary{cursor:pointer;font-weight:600;padding:12px 0}
"""


def html_report(report):
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>StreamScope · Capture comparison</title><style>', STYLE,
             '</style><main><header><small>STREAMSCOPE / CAPTURE COMPARISON</small>',
             '<h1>' + report["verdict"] + ' · Baseline vs current</h1>']
    first = report["first_divergence"]
    if first:
        names = ", ".join(escape(site["name"]) for site in first["sites"])
        parts.append(f'<p>Current edge {first["edge"]} · First confirmed paired mismatch · {names}</p>')
    else:
        parts.append("<p>No confirmed paired transfer mismatch. Check individual verdicts below.</p>")
    parts.append("</header>")
    for port in report["streams"]:
        status = port["verdict"]
        parts.append(f'<article><h2><b class="{status}">{status}</b> · {escape(port["name"])}</h2>')
        if "error" in port:
            parts.append("<p>" + escape(port["error"]) + "</p>")
        else:
            parts.append("<p>" + escape(", ".join(port["reasons"]).replace("_", " ")) + "</p>")
            parts.append(table(["Metric", "Baseline", "Current"], [
                ["Accepted transfers", *port["beats"]],
                ["Data bytes per cycle", *port["bytes_per_cycle"]],
                ["Peak stall (cycles)", *port["peak_stall"]]]))
            parts.extend(details(port))
        parts.append("</article>")
    return "".join(parts) + "</main></html>"


def details(port):
    for side, causes in port["incomplete_reasons"].items():
        if causes:
            yield f"<p>Incomplete {side} · {escape(', '.join(causes))}</p>"
    for kind, count in port["increased_findings"].items():
        event = port["first_excess"].get(kind)
        where = f' · count exceeded baseline at edge {event["edge"]}' if event else ""
        yield f"<p>{escape(kind)} +{count}{where}</p>"
    timing = port["timing_breach"] or port["first_timing_change"]
    if timing:
        label = "Timing budget exceeded" if port["timing_breach"] else "First timing change"
        yield f'<p>{label} · beat {timing["beat"]} · edges {timing["edges"]} · waits {timing["waits"]}</p>'
    issue = port["first_mismatch"]
    if not issue:
        return
    title = "First mismatch" if issue["confirmed"] else "Uncertain alignment"
    yield f'<h3>{title} · {escape(", ".join(issue["fields"]))}</h3>'
    if "reset_edge" in issue:
        yield f'<p>Different reset intervals at edge {issue["reset_edge"]}. Values are unpaired.</p>'
    keys = ("beat", "packet", "edge", "tick", "wait", "data", "keep", "strb", "last", "tid", "dest", "user")
    focus, nearby = [], []
    for side in ("baseline", "current"):
        center = issue[side]
        if center:
            focus.append([side, *(center[k] for k in keys)])
        else:
            yield f"<p>No corresponding {side} transfer.</p>"
        for direction, rows in issue.get("context", {}).get(side, {}).items():
            nearby.extend([side, direction, *(row[k] for k in keys)] for row in rows)
    yield table(["Capture", *keys], focus)
    if issue["confirmed"] and issue.get("bytes"):
        yield table(["Lane", "Baseline", "Current", "XOR"], [
            [c["lane"], hex(c["expected"]), hex(c["actual"]), hex(c["expected"] ^ c["actual"])]
            for c in issue["bytes"]])
    for side, window in issue.get("protocol", {}).items():
        for event in window["findings"]:
            yield (f'<p>{side} · edge {event["edge"]} · {escape(event["kind"])} · '
                   f'{escape(event["detail"])}</p>')
        if window["truncated"]:
            yield f"<p>Additional {side} findings omitted.</p>"
    if nearby:
        yield "<details><summary>Nearby transfers</summary>"
        yield table(["Capture", "Position", *keys], nearby)
        yield "</details>"


def junit_report(report):
    """Keep incomplete evidence visible as CI errors, separate from failures."""
    import re
    from xml.etree import ElementTree as ET

    def clean(value):
        return re.sub(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "�", value)

    streams = report["streams"]
    suite = ET.Element("testsuite", name="StreamScope.diff", tests=str(len(streams)),
                       failures=str(sum(p["verdict"] == "FAIL" for p in streams)),
                       errors=str(sum(p["verdict"] == "INCONCLUSIVE" for p in streams)))
    for port in streams:
        case = ET.SubElement(suite, "testcase", classname="StreamScope.diff", name=clean(port["name"]))
        if port["passed"]:
            continue
        status = port["verdict"]
        reason = port.get("error") or ", ".join(port["reasons"])
        node = ET.SubElement(case, "error" if status == "INCONCLUSIVE" else "failure",
                             type=status, message=clean(reason))
        lines = [status + " · " + reason]
        for side, causes in port.get("incomplete_reasons", {}).items():
            if causes:
                lines.append(side + " · " + ", ".join(causes))
        issue = port.get("first_mismatch")
        if issue:
            label = "Mismatch" if issue["confirmed"] else "Uncertain alignment"
            lines.append(label + " · " + ", ".join(issue["fields"]))
            for side in ("baseline", "current"):
                row = issue[side]
                if row:
                    lines.append(f'{side} beat {row["beat"]} edge {row["edge"]} tick {row["tick"]}')
                else:
                    lines.append(side + " · no corresponding transfer")
        if port.get("timing_breach"):
            lines.append("Timing budget exceeded at beat " + str(port["timing_breach"]["beat"]))
        node.text = clean("\n".join(lines))
    return ET.tostring(suite, encoding="unicode", xml_declaration=True)
