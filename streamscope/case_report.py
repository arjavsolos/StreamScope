"""Standalone, script-free failure summary."""
from html import escape


def render(case):
    fault = case["original"]
    rows = []
    for key,val in fault.items():
        name = escape(key.replace("_"," ").title())
        display = str(val)
        if key in ("address","expected","actual") and type(val) is int:
            display += f" ({val:#x})"
        rows.append(f"<tr><th>{name}</th><td>{escape(display)}</td></tr>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>StreamScope · Failure case</title>
<style>
body{{max-width:760px;margin:5vh auto;padding:16px;font:16px/1.5 system-ui;
color:#163448;background:#f1f5f7;overflow-wrap:anywhere}}
table{{background:white;width:100%;border-collapse:collapse}}
td,th{{text-align:left;padding:10px;border-bottom:1px solid #d7e2ea}}
th{{width:38%}}small{{color:#007063;font-weight:bold}}h1{{margin:.2em 0}}
code{{color:#155873}}
</style>
<small>STREAMSCOPE / VERIFIED CAPTURE</small>
<h1>{escape(fault["kind"].replace("_"," ").title())}</h1>
<p>{escape(case["protocol"])} · {escape(case["interface"])}</p>
<p>Original edges {case["first_edge"]}–{fault["edge"]} · Replay edge {case["expected"]["edge"]}</p>
<table>{''.join(rows)}</table>
<h2>Repeat the check</h2>
<p>From this folder with StreamScope installed, run <code>python -m streamscope replay .</code></p>
<p>The table uses original capture coordinates. The VCD contains sampled bus
values with synthetic timestamps. Replay checks the saved observation.
It does not execute RTL or verify a design fix.</p></html>"""
