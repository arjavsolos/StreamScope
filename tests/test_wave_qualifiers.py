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

    def test_partial_unknown_during_stall(self):
        pins = {k:k for k in ("tvalid", "tready", "tkeep", "tlast", "tdata")}
        initial = dict(tvalid="1", tready="0", tkeep="11", tlast="0", tdata="0"*16)
        for x in "xz":
            for lane in (0, 1):
                for keep in ("11", ("10", "01")[lane]):
                    for changed in (False, True):
                        with self.subTest(x=x, lane=lane, keep=keep, changed=changed):
                            monitor = Monitor(Port("s", pins, 16), 5, 0, 0)
                            monitor.step(1, 0, initial, False)
                            data = [f"{int(changed):08b}"] * 2
                            data[lane] = x*8
                            monitor.step(2, 10, dict(initial, tready="1", tkeep=keep,
                                         tlast="1", tdata="".join(reversed(data))), False)
                            counts = {"control": 1, "unknown": 1}
                            if changed:
                                counts["payload"] = 1
                            self.assertEqual(monitor.report()["counts"], counts)
                            self.assertEqual(monitor.stats["unknown"], 1)

    def test_unknown_ready_does_not_hide_known_change(self):
        pins = {k:k for k in ("tvalid", "tready", "tdata")}
        monitor = Monitor(Port("s", pins, 8), 5, 0, 0)
        monitor.step(1, 0, dict(tvalid="1", tready="0", tdata="00000000"), False)
        monitor.step(2, 1, dict(tvalid="1", tready="x", tdata="00000001"), False)
        self.assertEqual(monitor.report()["counts"], {"unknown": 1, "payload": 1})
        event = next(e for e in monitor.events if e["kind"] == "payload")
        self.assertIn("READY was unknown", event["hint"])
