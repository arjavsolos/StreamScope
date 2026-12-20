"""Run from the repo root using Playwright and optional CHROMIUM."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    source = Path(tmp)/"example.vcd"
    target = source.with_suffix(".html")
    cmd = [sys.executable,"-m","streamscope"]
    subprocess.run(cmd+["demo",str(source)],check=True)
    subprocess.run(cmd+["analyze",str(source),"--html",str(target)],check=True)
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    errors = []
    page.on("pageerror",lambda error: errors.append(error))
    page.goto(target.as_uri())
    assert "0x28" in page.inner_text("#detail")
    assert page.locator("tr.focus").count()==1
    page.select_option("#filter","control")
    assert "TLAST" in page.inner_text("#detail")
    page.set_viewport_size({"width":390,"height":800})
    assert page.evaluate("document.documentElement.scrollWidth <= 390")
    assert not errors, errors
    browser.close()
