"""Optional browser smoke test. Run with Playwright and Chromium installed."""
import os
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from streamscope.app import server
from streamscope.examples import demo, write_vcd


def check(page, url, clean, mixed):
    page.goto(url)
    page.locator("#demo").click()
    report = page.frame_locator("#frame")
    expect(report.locator("#location")).to_contain_text("Data changed · edge 8")
    expect(report.locator("#back")).to_be_disabled()
    report.locator("#next").click()
    expect(report.locator("#location")).to_contain_text("Control changed · edge 10")
    expect(report.locator("#next")).to_be_disabled()
    report.locator("#back").click()
    expect(report.locator("#marker")).to_contain_text("edge 8")
    for frame in page.frames:
        if frame.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError("Workspace overflow")

    page.locator("#reset").click()
    page.set_input_files("#file", clean)
    expect(report.locator("#detail")).to_contain_text("No findings")
    expect(report.locator("#review")).to_be_hidden()

    page.locator("#reset").click()
    page.set_input_files("#file", mixed)
    expect(report.locator("#location")).to_contain_text("top.z_axis · VALID dropped · edge 4")
    report.locator("#port").select_option("0")
    expect(report.locator("#detail")).to_contain_text("No findings")
    report.locator("#next").click()
    expect(report.locator("#port")).to_have_value("1")


def main():
    with server() as http, sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        clean = Path(tmp) / "clean.vcd"
        write_vcd(clean, demo(True))
        # A second interface shares READY and DATA but withdraws VALID while stalled.
        mixed = Path(tmp) / "mixed.vcd"
        text = clean.read_text().replace("$upscope", """$var wire 1 y z_axis_tvalid $end
$var wire 1 b z_axis_tready $end
$var wire 32 c z_axis_tdata $end
$upscope""")
        text = text.replace(" 1a ", " 1a 1y ").replace(" 0a ", " 0a 0y ")
        mixed.write_text(text.replace("#30 0! 1R 1a 1y", "#30 0! 1R 1a 0y"))
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
            for width in (1280, 375):
                page = browser.new_page(viewport={"width": width, "height": 850})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                check(page, "http://" + http.host, clean, mixed)
                if errors:
                    raise AssertionError(errors)
                page.close()
            browser.close()
        finally:
            http.shutdown()
            worker.join()


if __name__ == "__main__":
    main()
