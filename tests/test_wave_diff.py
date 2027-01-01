import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from streamscope.__main__ import main
from streamscope.examples import demo, write_vcd


class WaveDiff(unittest.TestCase):
    def compare(self, old, new, status, *options):
        with tempfile.TemporaryDirectory() as root:
            a, b = Path(root)/"a.vcd", Path(root)/"b.vcd"
            write_vcd(a, old)
            write_vcd(b, new)
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["diff",str(a),str(b),"--json",*options]),status)
            return json.loads(out.getvalue())["streams"][0]

    def test_equal_rate_corruption(self):
        p = self.compare(demo(True),demo(False),1)
        self.assertEqual(p["first_mismatch"]["current"]["beat"],4)
        self.assertEqual(p["increased_findings"],{"control":1,"payload":1})
        self.assertEqual(*p["bytes_per_cycle"])

    def test_timing(self):
        idle = (1,0,1,0,15,0)
        beat = (1,1,1,1,15,42)
        a, b = [beat,idle], [idle,beat]
        p = self.compare(a,b,0)
        self.assertEqual(p["first_timing_change"]["edges"],[1,2])
        self.assertIsNone(p["first_mismatch"])
        self.compare(a,b,1,"--strict-timing")
        self.compare(a,a,0,"--strict-timing")
        self.compare(a,b+[idle],1)
        self.assertTrue(self.compare([idle],[idle],1)["incomplete"])

    def test_truncated(self):
        a = list(demo(True))
        self.assertIsNone(self.compare(a,a[:-1],1)["first_mismatch"]["current"])

    def test_end_of_capture(self):
        stall = (1,1,0,1,15,12)
        beat = (1,1,1,1,15,12)
        old = [stall,beat,(1,0,0,0,15,0)]
        new = [stall,beat,stall]
        self.assertTrue(self.compare(old,new,1,"--strict-timing")["incomplete"])
        with tempfile.TemporaryDirectory() as root, redirect_stdout(io.StringIO()):
            path = Path(root)/"pending.vcd"
            write_vcd(path,new)
            self.assertEqual(main(["analyze",str(path),"--require-drained","--no-html"]),1)


class FirstDivergence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old, self.new = (Path(tmp.name)/f"{name}.vcd" for name in ("old","new"))

    def run_diff(self, *flags, code=1):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["diff", str(self.old), str(self.new), *flags]), code)
        return out.getvalue()

    def result(self, **kwargs):
        return json.loads(self.run_diff("--json", **kwargs))

    def test_protocol_window(self):
        stall = (1,1,0,0,15,1)
        idle = (1,0,0,0,15,0)
        beat = (1,1,1,1,15,2)
        write_vcd(self.old, [stall, idle, beat])
        write_vcd(self.new, [idle, stall, (1,1,1,1,15,3), stall, idle])
        site, = json.loads(self.run_diff("--json", "--context", "0"))["first_divergence"]["sites"]
        old, = site["protocol"]["baseline"]["findings"]
        self.assertEqual((old["kind"], old["edges_before"], old["tick"]), ("withdrawn", 1, 15))
        events = site["protocol"]["current"]["findings"]
        self.assertEqual([(e["kind"], e["edges_before"]) for e in events],
                         [("control", 0), ("payload", 0)])
        self.assertIn("protocol payload at edge 3", self.run_diff())

    def test_exclude_earlier_protocol_findings(self):
        for boundary in [(0,0,0,0,15,0), (1,1,1,1,15,5)]:
            with self.subTest(boundary=boundary):
                prefix = [(1,1,0,1,15,1), (1,0,0,0,15,0), boundary]
                for path, value in [(self.old, 1), (self.new, 2)]:
                    path.unlink(missing_ok=True)
                    write_vcd(path, prefix + [(1,1,1,1,15,value)])
                site, = self.result()["first_divergence"]["sites"]
                for window in site["protocol"].values():
                    self.assertEqual(window, dict(start_edge=4, truncated=False, findings=[]))

    def test_protocol_limit(self):
        write_vcd(self.old, [(1,1,1,1,15,0)])
        write_vcd(self.new, [(1,1,0,1,15,1), (1,0,0,0,15,0)] * 9 + [(1,1,1,1,15,1)])
        window = self.result()["first_divergence"]["sites"][0]["protocol"]["current"]
        self.assertTrue(window["truncated"])
        self.assertEqual([e["edge"] for e in window["findings"]], list(range(2,17,2)))
        self.assertIn("Additional protocol findings omitted", self.run_diff())

    def test_pipeline(self):
        from streamscope.examples import write_pipeline_demo
        write_pipeline_demo(self.new)
        raw = self.new.read_text(encoding="ascii")
        word = 0x12340005
        clean = raw.replace(f"b{word ^ 256:b} data2", f"b{word:b} data2")
        self.old.write_text(clean, encoding="ascii")
        first = self.result()["first_divergence"]
        self.assertEqual(first["edge"], 10)
        site, = first["sites"]
        self.assertEqual((site["name"], site["current"]["beat"]), ("top.output", 5))
        self.assertEqual(site["bytes"], [dict(lane=1, expected=0, actual=1)])
        self.assertIn("lane 1: 0x00 → 0x01 (XOR 0x01)", self.run_diff())
        # Source and buffer change simultaneously, before the output mismatch.
        for stage, beat in ((0, 5), (1, 3)):
            token = f"b{0x12340000+beat:b} data{stage}"
            raw = raw.replace(token, f"b0 data{stage}")
        self.new.write_text(raw, encoding="ascii")
        first = self.result()["first_divergence"]
        self.assertEqual(first["edge"], 6)
        self.assertEqual([s["name"] for s in first["sites"]], ["top.buffer", "top.source"])

    def test_uncertain_alignment_and_count(self):
        beat = (1,1,1,1,15,42)
        write_vcd(self.old, [beat, beat])
        write_vcd(self.new, [beat])
        self.assertIsNone(self.result()["first_divergence"])
        raw = self.new.read_text(encoding="ascii")
        self.new.write_text(raw.replace("1b ", "xb ") + "#10 0! 1b b0 c #15 1!", encoding="ascii")
        result = self.result()
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        self.assertIsNone(result["first_divergence"])
        self.assertFalse(result["streams"][0]["first_mismatch"]["confirmed"])

    def test_masks_and_distinct_edges(self):
        idle = (1,0,1,0,15,0)
        write_vcd(self.old, [(1,1,1,1,3,0xaaaa), idle])
        write_vcd(self.new, [idle, (1,1,1,1,1,0xbb)])
        first = self.result()["first_divergence"]
        site, = first["sites"]
        self.assertEqual((site["baseline"]["edge"], first["edge"]), (1,2))
        self.assertEqual(site["fields"], ["data", "keep", "strb"])
        self.assertEqual(site["bytes"], [dict(lane=0,expected=0xaa,actual=0xbb)])

    def test_clean_and_timing_only(self):
        idle, beat = (1,0,1,0,15,0), (1,1,1,1,15,42)
        write_vcd(self.old, [beat, idle])
        write_vcd(self.new, [idle, beat])
        self.assertIsNone(self.result(code=0)["first_divergence"])
        self.assertIsNone(json.loads(self.run_diff("--strict-timing", "--json"))["first_divergence"])

    def test_neighbors_and_opt_out(self):
        words = [(1,1,1,1,15,i) for i in range(7)]
        write_vcd(self.old, words)
        words[3] = (1,1,1,1,15,99)
        write_vcd(self.new, words)
        site, = self.result()["first_divergence"]["sites"]
        for side in ("baseline", "current"):
            nearby = site["context"][side]
            self.assertEqual([r["beat"] for r in nearby["before"]], [2,3])
            self.assertEqual([r["beat"] for r in nearby["after"]], [5,6])
        self.assertIn("after beat 5", self.run_diff())
        self.assertNotIn("after beat", self.run_diff("--context", "0"))
        report = json.loads(self.run_diff("--json", "--context", "0"))
        self.assertNotIn("context", report["streams"][0]["first_mismatch"])

    def test_context_boundaries(self):
        beat = (1,1,1,1,15,1)
        reset = (0,0,0,0,0,0)
        words = [beat, reset, beat, beat, beat, beat]
        write_vcd(self.old, words)
        words[2] = (1,1,1,1,15,9)
        write_vcd(self.new, words)
        raw = self.new.read_text(encoding="ascii")
        self.new.write_text(raw.replace("#40 0! 1R 1a", "#40 0! 1R xa"), encoding="ascii")
        site, = self.result()["first_divergence"]["sites"]
        for side in ("baseline", "current"):
            self.assertFalse(site["context"][side]["before"])
        self.assertEqual([r["edge"] for r in site["context"]["current"]["after"]], [4])
        self.assertEqual([r["edge"] for r in site["context"]["baseline"]["after"]], [4,5])

    def test_context_missing_tail(self):
        beat = (1,1,1,1,15,1)
        write_vcd(self.old, [beat]*4)
        write_vcd(self.new, [beat]*2)
        report = self.result()
        self.assertIsNone(report["first_divergence"])
        context = report["streams"][0]["first_mismatch"]["context"]
        self.assertEqual([r["beat"] for r in context["current"]["before"]], [1,2])
        self.assertEqual(context["current"]["after"], [])
        self.assertEqual([r["beat"] for r in context["baseline"]["after"]], [4])

    def test_context_limit(self):
        from contextlib import redirect_stderr
        for bad in ("-1", "33"):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                self.run_diff("--context", bad)
            self.assertEqual(error.exception.code, 2)

    def test_wide_bit_directions(self):
        def capture(path, word, keep, strobe):
            path.write_text(f"""$var wire 1 ! clk $end
$var wire 1 v in_tvalid $end
$var wire 1 r in_tready $end
$var wire 512 d in_tdata $end
$var wire 64 k in_tkeep $end
$var wire 64 s in_tstrb $end
$enddefinitions $end
#0 0! 1v 1r b{word:b} d b{keep:b} k b{strobe:b} s
#5 1!
""", encoding="ascii")
        full = (1 << 64) - 1
        capture(self.old, (1 << 510) | 0xffff81, full, full)
        capture(self.new, (1 << 511) | 0x42, full ^ 2, full ^ 6)
        expected = dict(rising=[1, 6, 511], falling=[0, 7, 510])
        report = self.result()
        self.assertEqual(report["first_divergence"]["sites"][0]["changed_bits"], expected)
        self.assertEqual(report["streams"][0]["first_mismatch"]["changed_bits"], expected)
        self.assertIn("TDATA 0 → 1: 1, 6, 511", self.run_diff("--context", "0"))

    def test_mask_change_only(self):
        write_vcd(self.old, [(1,1,1,1,15,0xff00)])
        write_vcd(self.new, [(1,1,1,1,1,0)])
        site, = self.result()["first_divergence"]["sites"]
        self.assertEqual(site["changed_bits"], dict(rising=[], falling=[]))
        self.assertIn("No differing bits", self.run_diff())

    def test_dense_bit_list(self):
        write_vcd(self.old, [(1,1,1,1,15,0)])
        write_vcd(self.new, [(1,1,1,1,15,0xffffffff)])
        site, = self.result()["first_divergence"]["sites"]
        self.assertEqual(site["changed_bits"]["rising"], list(range(32)))
        self.assertIn("(+16 more)", self.run_diff())

    def test_uncertain_bits_omitted(self):
        beat = (1,1,1,1,15,1)
        write_vcd(self.old, [beat, beat])
        write_vcd(self.new, [beat, (1,1,1,1,15,2)])
        raw = self.new.read_text(encoding="ascii").replace("1b ", "xb ", 1)
        self.new.write_text(raw, encoding="ascii")
        issue = self.result()["streams"][0]["first_mismatch"]
        self.assertIn("data", issue["fields"])
        self.assertFalse(issue["confirmed"])
        self.assertNotIn("protocol", issue)
        self.assertNotIn("changed_bits", issue)

    def test_simultaneous_changes(self):
        idle = (1,0,1,0,15,0)
        write_vcd(self.old, [(1,1,1,1,15,1), idle])
        write_vcd(self.new, [idle, (1,1,1,1,15,2)])
        port, = self.result()["streams"]
        self.assertEqual(port["first_timing_change"]["edges"], [1,2])
        self.assertEqual(port["first_mismatch"]["fields"], ["data"])

    def test_pending_side(self):
        beat = (1,1,1,1,15,1)
        write_vcd(self.old, [beat])
        write_vcd(self.new, [beat, (1,1,0,1,15,2)])
        result = self.result()
        self.assertEqual(result["verdict"], "INCONCLUSIVE")
        reasons = result["streams"][0]["incomplete_reasons"]
        self.assertEqual(reasons, {"baseline": [], "current": ["pending offer"]})
        self.assertIn("Incomplete current", self.run_diff())

    def test_rate_gate_without_corruption(self):
        beat = (1,1,1,1,15,1)
        write_vcd(self.old, [beat])
        write_vcd(self.new, [(1,0,1,0,15,0), beat])
        port, = self.result()["streams"]
        self.assertEqual(port["verdict"], "FAIL")
        self.assertEqual(port["reasons"], ["throughput_drop"])
        self.assertIsNone(port["first_mismatch"])

    def test_first_excess_uses_baseline_count(self):
        fault = [(1,1,0,1,15,1), (1,0,1,0,15,0)]
        beat = (1,1,1,1,15,1)
        write_vcd(self.old, fault + [beat])
        write_vcd(self.new, fault * 2 + [beat])
        port, = self.result()["streams"]
        event = port["first_excess"]["withdrawn"]
        self.assertEqual((event["edge"], event["tick"]), (4,35))
        self.assertIn("Count exceeded baseline at edge 4", self.run_diff())

    def test_packet_position_after_last(self):
        prefix = [(1,1,1,1,15,1), (1,1,1,0,15,2)]
        write_vcd(self.old, prefix + [(1,1,1,1,15,3)])
        write_vcd(self.new, prefix + [(1,1,1,1,15,4)])
        row = self.result()["first_divergence"]["sites"][0]["current"]
        self.assertEqual((row["beat"], row["packet"], row["packet_beat"]), (3,2,2))
        self.assertIn("Captured packet 2 beat 2", self.run_diff())

    def test_cross_reset_alignment(self):
        beat, reset, idle = (1,1,1,1,15,1), (0,0,0,0,0,0), (1,0,1,0,15,0)
        for a, b in ((beat, idle), (idle, beat)):
            write_vcd(self.old, [a, reset, b])
            write_vcd(self.new, [b, reset, a])
            report = self.result()
            self.assertEqual(report["verdict"], "FAIL")
            self.assertIsNone(report["first_divergence"])
            self.assertEqual(report["streams"][0]["first_mismatch"]["reset_edge"], 2)
            self.old.unlink()
            self.new.unlink()

    def test_drift_limit_checks_later_beats(self):
        beat, idle = (1,1,1,1,15,42), (1,0,1,0,15,0)
        write_vcd(self.old, [beat, beat, idle, idle])
        write_vcd(self.new, [idle, beat, idle, beat])
        self.run_diff("--max-drift", "2", code=0)
        port, = json.loads(self.run_diff("--json", "--max-drift", "1"))["streams"]
        self.assertEqual(port["first_timing_change"]["beat"], 1)
        self.assertEqual(port["timing_breach"]["beat"], 2)

    def test_pressure_edges(self):
        beat, stall = (1,1,1,1,15,42), (1,1,0,1,15,42)
        write_vcd(self.old, [beat])
        write_vcd(self.new, [stall, stall, beat])
        traffic = self.result()["streams"][0]["traffic"]
        self.assertIsNone(traffic["baseline"]["peak_edges"])
        self.assertEqual(traffic["current"]["peak_edges"], [1,2])
        self.assertEqual(traffic["current"]["data_bytes"], 4)
        self.assertIn("Peak stall edges 1 2", self.run_diff())

    def test_html_comparison(self):
        write_vcd(self.old, demo(True))
        write_vcd(self.new, demo(False))
        page = self.old.with_suffix(".html")
        result = json.loads(self.run_diff("--json", "--html", str(page)))
        self.assertEqual(result["verdict"], "FAIL")
        markup = page.read_text(encoding="utf-8")
        self.assertIn("top.m_axis", markup)
        self.assertIn("Current edge 8", markup)
        self.assertNotIn("<script", markup)
        from streamscope.diff_reports import save
        with self.assertRaises(FileExistsError):
            save(page, "overwrite")
        self.assertEqual(page.read_text(encoding="utf-8"), markup)

    def test_offline_evidence(self):
        write_vcd(self.old, demo(True))
        write_vcd(self.new, demo(False))
        report = self.result()
        from streamscope.diff_reports import html_report
        report["streams"][0]["name"] = "<script>alert(1)</script>"
        page = html_report(report)
        self.assertNotIn("<script>", page)
        for needle in ("&lt;script&gt;", "0x28", "0x29", "XOR", "payload", "Nearby transfers"):
            self.assertIn(needle, page)
        self.assertNotIn("Nearby transfers", html_report(json.loads(
            self.run_diff("--json", "--context", "0"))))

    def test_junit_distinguishes_incomplete(self):
        from xml.etree import ElementTree as ET
        beat = (1,1,1,1,15,1)
        for label, rows, code, tag in [
                ("good", [beat], 0, None), ("diff", [(1,1,1,1,15,2)], 1, "failure"),
                ("pending", [beat, (1,1,0,1,15,3)], 1, "error")]:
            write_vcd(self.old, [beat])
            write_vcd(self.new, rows)
            xml = self.old.with_name(label + ".xml")
            self.run_diff("--junit", str(xml), code=code)
            suite = ET.parse(xml).getroot()
            case, = suite.findall("testcase")
            self.assertEqual(case.get("name"), "top.m_axis")
            self.assertEqual([e.tag for e in case], [tag] if tag else [])
            if tag == "failure":
                self.assertIn("edge 1", case.find(tag).text)
            self.old.unlink()
            self.new.unlink()
