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
    expect(page.locator("#metrics b").nth(2)).to_have_text("5")
    expect(page.locator("#metrics b").nth(3)).to_have_text("2")
    report = page.frame_locator("#frame")
    expect(report.locator("#location")).to_contain_text("Data changed · edge 8")
    expect(report.locator("#evidence")).to_contain_text("Backpressure began at edge 7.")
    expect(report.locator("#category")).to_have_text("Protocol violation")
    expect(report.locator("#check")).to_contain_text("FIFO read pointer")
    expect(report.locator("#back")).to_be_disabled()
    report.locator("#next").click()
    expect(report.locator("#location")).to_contain_text("Control changed · edge 10")
    expect(report.locator("#check")).to_contain_text("TLAST generator")
    expect(report.locator("#evidence")).to_contain_text("edge 10")
    expect(report.locator("#next")).to_be_disabled()
    report.locator("#back").click()
    expect(report.locator("#marker")).to_contain_text("edge 8")
    report.locator("#jumpWave").click()
    viewport = report.locator("#viewport")
    position = report.locator("#position")
    edge = report.locator("#edge")
    expect(edge).to_have_value("8")
    report.locator("#mark").click()
    viewport.press("ArrowRight")
    expect(position).to_contain_text("A 8 · B 9 · Δ 1")
    viewport.press("Shift+ArrowLeft")
    expect(position).to_contain_text("A 7 · B 9 · Δ 2")
    report.locator("#swap").click()
    expect(position).to_contain_text("A 9 · B 7 · Δ -2")
    edge.fill("11")
    report.locator("#go").click()
    expect(report.locator("#seek")).to_have_value("7")
    edge.fill("10")
    edge.press("Enter")
    expect(report.locator("#right")).to_be_disabled()
    report.locator("#plus").click()
    report.locator("#plus").click()
    expect(report.locator("#zoom")).to_contain_text("Edges 8–10")
    expect(report.locator("#plus")).to_be_disabled()
    viewport.press("PageUp")
    expect(edge).to_have_value("7")
    viewport.press("Home")
    expect(edge).to_have_value("1")
    viewport.press("Shift+End")
    expect(position).to_contain_text("A 10 · B 1")
    viewport.press("End")
    expect(edge).to_have_value("10")
    report.locator("#minus").click()
    expect(report.locator("#zoom")).to_contain_text("Edges 5–10")
    report.locator("#picker summary").click()
    search = report.locator("#search")
    search.fill("M_AXIS.TDATA")
    expect(report.locator("#pins label:visible")).to_have_count(1)
    search.fill("nothing_found")
    expect(report.locator("#empty")).to_be_visible()
    report.locator("#alloff").click()
    expect(report.locator("#grid tr")).to_have_count(2)
    report.locator("#defaults").click()
    expect(search).to_have_value("")
    expect(report.locator("#grid tr")).to_have_count(6)
    expect(report.locator("#grid th").nth(2)).to_have_text("TVALID · top.m_axis")
    report.locator("#picker summary").click()
    cell = report.locator("#grid tr").first.locator(".cursor")
    if page.viewport_size["width"] < 600:
        cell.tap()
    else:
        cell.click()
    if not cell.evaluate("""cell => {
        const box = cell.closest('#viewport').getBoundingClientRect();
        const heading = cell.parentNode.firstChild.getBoundingClientRect();
        const rect = cell.getBoundingClientRect();
        return rect.left >= heading.right - 1 && rect.right <= box.right + 1;
    }"""):
        raise AssertionError("Cursor obscured by the signal column")

    for frame in page.frames:
        if frame.evaluate("document.documentElement.scrollWidth > innerWidth"):
            raise AssertionError("Workspace overflow")

    page.get_by_role("button", name="Transactions").click()
    report.locator("#body button").first.click()
    expect(report.locator("#inspect dd")).to_have_count(13)
    expect(report.locator("#inspect")).to_contain_text("top.m_axis")
    report.locator("#boundary").select_option("last")
    expect(report.locator("#inspect")).to_be_hidden()
    expect(report.locator("#body tr")).to_have_count(2)
    report.locator("#start").fill("25")
    report.locator("#end").fill("10")
    expect(report.locator("#count")).to_contain_text("Through tick must")
    report.locator("#clear").click()
    expect(report.locator("#body tr")).to_have_count(5)

    page.locator("#reset").click()
    page.locator("#example").click()
    expect(report.locator("#status")).to_have_text("FAIL")
    expect(page.locator("#status")).to_contain_text("Path FAIL · Interfaces PASS")
    expect(report.locator("#alerts")).to_contain_text("top.buffer → top.output · beat 5")
    expect(report.locator("nav button").nth(1)).to_have_attribute("aria-pressed", "true")
    report.locator("#previousLink").click()
    expect(report.locator("#linkPosition")).to_have_text("Link 1 of 2")
    report.locator("#nextLink").click()
    expect(report.locator("#linkPosition")).to_have_text("Link 2 of 2")
    expect(report.locator("#trace tr.input")).to_contain_text("0x12340005")
    expect(report.locator("#trace tr.output")).to_contain_text("0x12340105")
    expect(report.locator("article table").first).to_contain_text("0x01")
    expect(report.locator("#samples b")).to_contain_text("top.output · accepted at edge 10")
    expect(report.locator("#samples tr").filter(has_text="TDATA").locator(".at")).to_have_text("0x12340105")
    report.locator("#trace tr.input button").click()
    expect(report.locator("#samples b")).to_contain_text("top.buffer · accepted at edge 8")
    expect(report.locator("#samples tr").filter(has_text="TDATA").locator(".at")).to_have_text("0x12340005")
    expect(page.locator("#add")).to_be_disabled()
    earlier = page.get_by_role("button", name="Move earlier top.output")
    earlier.scroll_into_view_if_needed()
    earlier.click()
    expect(page.locator("#path li").nth(1)).to_contain_text("top.output")
    expect(page.locator("#tabs")).not_to_contain_text("Pipeline")
    expect(page.locator("#status")).not_to_contain_text("Path FAIL")
    page.get_by_role("button", name="Remove top.output").click()
    expect(page.locator("#stage")).to_have_value("top.output")
    page.locator("#compare").click()
    expect(report.locator("#status")).to_have_text("PASS")
    page.locator("#budget").fill("1")
    page.locator("#compare").click()
    expect(report.locator("#alerts")).to_contain_text("latency exceeded")
    page.locator("#budget").fill("2")
    page.locator("#compare").click()
    expect(report.locator("#status")).to_have_text("PASS")
    add = page.locator("#add")
    expect(add).to_be_enabled()
    add.scroll_into_view_if_needed()
    if page.viewport_size["width"] < 600:
        add.tap()
    else:
        add.click()
    expect(page.locator("#path li").nth(2)).to_contain_text("top.output")
    expect(page.locator("#tabs")).not_to_contain_text("Pipeline")
    page.locator("#compare").click()
    expect(page.locator("#status")).to_contain_text("Path FAIL")
    expect(report.locator("#status")).to_have_text("FAIL")
    page.locator("#reset").click()
    page.set_input_files("#file", clean)
    expect(report.locator("#detail")).to_contain_text("No findings")
    start = page.locator("#start")
    expect(start).to_have_attribute("max", "10")
    start.fill("11")
    page.locator("#load").click()
    expect(page.locator("#start:invalid")).to_have_count(1)
    expect(report.locator("#extent")).to_contain_text("Sampled edges 1–10")
    page.route("**/*", lambda route: route.fulfill(
        status=400, content_type="application/json", body='{"error":"Window unavailable"}'
    ), times=1)
    start.fill("4")
    page.locator("#load").click()
    expect(page.locator("#status")).to_contain_text("Showing the previous report")
    expect(report.locator("#extent")).to_contain_text("Sampled edges 1–10")
    expect(page.locator("#load")).to_be_enabled()
    page.locator("#load").click()
    expect(report.locator("#extent")).to_contain_text("Sampled edges 4–10")
    expect(report.locator("#review")).to_be_hidden()
    expect(report.locator("#diagnosis")).to_be_hidden()

    page.locator("#reset").click()
    page.set_input_files("#file", mixed)
    expect(report.locator("#location")).to_contain_text("top.z_axis · VALID dropped · edge 4")
    expect(report.locator("#check")).to_contain_text("VALID clear")
    report.locator("#port").select_option("0")
    expect(report.locator("#diagnosis")).to_be_hidden()
    expect(report.locator("#detail")).to_contain_text("No findings")
    report.locator("#next").click()
    expect(report.locator("#port")).to_have_value("1")


def check_memory(page):
    from test_wave_axi4 import MemoryBus

    fixture = MemoryBus()
    try:
        wave = fixture.trace(dict(awvalid=1, wvalid=1, wlast=1, wstrb=15, wdata=3),
                             dict(bvalid=1), dict(arvalid=1),
                             dict(rvalid=1, rlast=1, rdata=7))
        page.locator("#reset").click()
        page.locator("#mode").select_option("memory")
        page.locator("#readback").check()
        page.set_input_files("#file", wave)
        report = page.frame_locator("#frame")
        expect(report.locator("#rows tr")).to_have_count(2)
        report.locator("#issues").check()
        expect(report.locator("#rows tr")).to_have_count(1)
        expect(report.locator("#rows")).to_contain_text("Read")
        report.locator("#cycles").fill("100")
        expect(report.locator("#rows tr")).to_have_count(0)
        report.locator("#clear").click()
        expect(report.locator("#rows tr")).to_have_count(2)
    finally:
        fixture.doCleanups()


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
                page = browser.new_page(viewport={"width": width, "height": 850},
                                        has_touch=width < 600, is_mobile=width < 600)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                print(f"Checking {width}px workspace", flush=True)
                try:
                    check(page, "http://" + http.host, clean, mixed)
                    check_memory(page)
                finally:
                    if errors:
                        print(errors, flush=True)
                if errors:
                    raise AssertionError(errors)
                page.close()
            browser.close()
        finally:
            http.shutdown()
            worker.join()


if __name__ == "__main__":
    main()
