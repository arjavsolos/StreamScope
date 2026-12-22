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
