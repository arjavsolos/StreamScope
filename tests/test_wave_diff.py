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
