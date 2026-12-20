import unittest
from streamscope.path import ByteTracker


def beat(data,keep,last=0,strb=None):
    return dict(tdata=data,tkeep=keep,tlast=last,tstrb=keep if strb is None else strb)


class Repack(unittest.TestCase):
    def setUp(self):
        self.t=ByteTracker("a","b",16)

    def test_sparse_and_separate_end(self):
        self.t.step(1,False,beat(0x22ff11,5,1),beat(0x11,1))
        self.t.step(2,False,{},beat(0x22,1))
        self.t.step(3,False,{},beat(0,0,1))
        self.t.step(4,False,beat(0,0,1),beat(0,0,1))
        r=self.t.report()
        self.assertIsNone(r["first_problem"])
        self.assertEqual((r["matched"],r["matched_packets"],r["mean_latency"]),(2,2,0.5))

    def test_reordered(self):
        self.t.step(1,False,beat(1,1),{})
        self.t.step(2,False,beat(2,1),beat(0x0102,3))
        self.assertEqual(self.t.problem["source_edge"],1)
        self.assertEqual(self.t.problem["actual"],2)

    def test_position(self):
        self.t.step(1,False,beat(1,1,0,0),beat(2,1,0,0))
        self.assertEqual(self.t.matches,1)
        self.t.step(2,False,beat(0,1),beat(0,1,0,0))
        self.assertEqual(self.t.problem["actual"],"position")

    def test_reset_unknown(self):
        self.t.step(1,False,beat(1,1,1),{})
        self.t.step(2,True,None,None)
        self.assertEqual(self.t.report()["flushed"],2)
        self.t.step(3,False,None,{})
        self.assertIn("Unknown",self.t.problem["reason"])

    def test_pending_end(self):
        self.t.step(1,False,beat(1,1,1),beat(1,1))
        self.assertEqual(self.t.report()["pending"],1)
        self.t.step(2,False,beat(2,1),beat(2,1))
        self.assertEqual(self.t.problem["expected"],"TLAST")

    def test_vcd_auto_selection(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from streamscope.analyze import analyze
        with TemporaryDirectory() as temp:
            path=Path(temp)/"width.vcd"
            path.write_text("""$var wire 1 ! clk $end
$var wire 1 a in_tvalid $end
$var wire 1 b in_tready $end
$var wire 8 c in_tdata $end
$var wire 1 d out_tvalid $end
$var wire 1 b out_tready $end
$var wire 16 e out_tdata $end
$enddefinitions $end
#0 0! 1a 1b b1 c 0d #5 1! #10 0! b10 c 1d b1000000001 e #15 1!
""")
            link=analyze(path,track=[("in","out")])["paths"][0]
            self.assertEqual((link["unit"],link["matched"],link["pending"]),("bytes",2,0))
