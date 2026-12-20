"""Optional browser test after check.sh. Requires Playwright and Chromium."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    errors=[]
    page.on("pageerror",lambda err: errors.append(err))
    page.goto(Path("dashboard/trace.html").resolve().as_uri())
    assert "260" in page.inner_text("h1")
    assert "lane(s) 0" in page.inner_text("#explain")
    page.click("#back")
    assert "STALL" in page.inner_text("#detail")
    page.click("#jump")
    assert "TRANSFER" in page.inner_text("#detail")
    page.click("#next")
    assert "261" in page.inner_text("#detail")
    page.set_input_files("#upload", "build/trace.json")
    page.wait_for_function("document.querySelector('#detail').textContent.includes('260')")
    page.set_input_files("#upload", dict(name="bad.json",mimeType="application/json",buffer=b"{}"))
    page.wait_for_selector("#error:visible")
    page.set_viewport_size(dict(width=390,height=820))
    page.click("#example")
    assert page.evaluate("document.documentElement.scrollWidth<=390")
    assert not errors, errors
    browser.close()
print("PASS waveform viewer")
