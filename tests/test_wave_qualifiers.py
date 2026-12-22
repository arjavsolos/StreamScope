import unittest

from streamscope.analyze import Monitor
from streamscope.vcd import Port


class Qualifiers(unittest.TestCase):
    def test_lane_table(self):
        pins = {k:k for k in ("tvalid", "tready", "tkeep", "tstrb", "tdata")}
        for keep in range(16):
            for strobe in range(16):
                k, s = f"{keep:04b}", f"{strobe:04b}"
                illegal = ("0", "1") in zip(k, s)
                for valid, ready in ("00", "01", "10", "11"):
                    with self.subTest(k=k, s=s, valid=valid, ready=ready):
                        monitor = Monitor(Port("s", pins, 32), 1, 0, 0)
                        monitor.step(1, 0, dict(tvalid=valid, tready=ready,
                                     tkeep=k, tstrb=s, tdata="0"*32), False)
                        expected = {"qualifier": 1} if illegal and valid == "1" else {}
                        self.assertEqual(monitor.report()["counts"], expected)
