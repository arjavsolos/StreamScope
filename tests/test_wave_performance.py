import unittest
from streamscope.analyze import Monitor, analyze
from streamscope.vcd import Port


class Performance(unittest.TestCase):
    def setUp(self):
        pins = {k:k for k in ("tdata","tkeep","tstrb","tvalid","tready")}
        self.m = Monitor(Port("stream",pins,16),0,0,0)

    def step(self, edge, valid, ready, reset=False):
        self.m.step(edge, edge*10, dict(tdata="0"*16, tkeep="11", tstrb="01",
                                      tvalid=valid,tready=ready),reset)

    def test_payload_and_stalls(self):
        self.step(1,"1","0",True)
        for edge, pair in enumerate(["10","10","11","01","00","0x","10","11"],2):
            self.step(edge,*pair)
        report = self.m.report(125)
        f = report["performance"]
        self.assertEqual(report["stats"]["bytes"],4)
        self.assertEqual(f["data_bytes"],2)
        self.assertEqual(f["payload_MB_s"],31.25)
        self.assertEqual(f["payload_capacity_used"],0.125)
        self.assertEqual(f["ready_without_valid"],1)
        self.assertEqual(f["blocked_fraction"],0.6)
        self.assertEqual((f["stall_runs"],f["longest_stall_start"]),(2,2))

    def test_missing_data(self):
        self.assertIsNone(self.m.report(125)["performance"]["payload_MB_s"])
        self.step(1,"x","1")
        self.step(2,"0","1")
        f = self.m.report()["performance"]
        self.assertIsNone(f["blocked_fraction"])
        self.assertIsNone(f["payload_MB_s"])
        self.assertIn("source pacing", f["hint"])

    def test_invalid_frequency(self):
        for rate in (0,-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                analyze(None,clock_mhz=rate)
