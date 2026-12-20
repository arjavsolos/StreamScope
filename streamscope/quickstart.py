"""Self-check the installed analyzer and show two contrasting captures."""
from pathlib import Path
from tempfile import mkdtemp

from .analyze import analyze
from .examples import demo, write_vcd
from .report import render


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><title>First run · StreamScope</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{max-width:680px;margin:6vh auto;padding:20px;background:#f3f6fa;
font:17px/1.55 system-ui;color:#163248}small{font-weight:bold;color:#006e67}
section{background:white;border:1px solid #d6dfe6;padding:22px;margin:16px 0;border-radius:12px}
h1,h2{line-height:1.2;margin:10px 0}h2{font-size:20px}
a{color:#125c93;font-weight:600}code{overflow-wrap:anywhere}
</style>
<small>STREAMSCOPE / FIRST RUN</small>
<h1>What changed while the receiver waited?</h1>
<p>Both simulations transferred five words. During a stall, the sender must
hold the offered word and its control signals until the receiver accepts it.</p>
<section><h2>1 · Inspect the two failures</h2>
<p>At tick 75, the low byte changes from <code>0x28</code> to <code>0x29</code>.
At tick 95, TLAST changes from 0 to 1. Select each event and compare the
highlighted row with the previous clock edge.</p>
<a href="fault.html">Inspect the stalled transfers →</a></section>
<section><h2>2 · Compare the corrected capture</h2>
<p>The receiver still stalls. This time the sender holds the values steady.
Check that the same five transfers complete with no findings.</p>
<a href="clean.html">View the clean report →</a></section>
<h2>3 · Try your own waveform</h2>
<p>From a directory containing your VCD, replace <code>design.vcd</code> with
your filename. Choose a new report name to avoid overwriting an earlier run.</p>
<code>python -m streamscope list design.vcd</code><br>
<code>python -m streamscope analyze design.vcd --html design.html</code>
</html>"""


def run(open_browser):
    root = Path(mkdtemp(prefix="streamscope-demo-", dir=Path.cwd()))
    for name, expected in (("fault", [("payload", 75), ("control", 95)]), ("clean", [])):
        wave = root / f"{name}.vcd"
        write_vcd(wave, demo(clean=name == "clean"))
        report = analyze(wave)
        port, = report["streams"]
        events = [(event["kind"], event["time"]) for event in port["events"]]
        if events != expected or port["stats"]["beats"] != 5:
            raise ValueError(f"Unexpected {name} demo results in {root}")
        wave.with_suffix(".html").write_text(render(report), encoding="utf-8")
        print(f"{name} · 5 accepted transfers · {len(events)} findings")
    index = root / "index.html"
    index.write_text(PAGE, encoding="utf-8")
    print("Self-check passed. Open", index.as_uri())
    if open_browser:
        import webbrowser
        if not webbrowser.open(index.as_uri()):
            print("Browser unavailable. Open the link above manually.")
    return 0
