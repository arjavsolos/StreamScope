"""Check the differential test harness without requiring a simulator."""
import tempfile
import unittest
from pathlib import Path

from benchmarks.parity.check import reference, verify_dump, verify_samples


class Parity(unittest.TestCase):
    def test_first_fault_is_sticky_until_reset(self):
        rows = [(0,0,0,0,0,0), (1,1,0,0,1,0x11), (1,1,0,1,0,0x22),
                (1,0,0,0,0,0), (0,0,0,0,0,0), (1,1,1,1,5,0)]
        samples, events, totals = reference(rows)
        self.assertEqual(events, [(3,"control"), (3,"payload"), (4,"withdrawn")])
        self.assertEqual(samples[3], (3,0,0,0,2,2,6,2,0))
        self.assertEqual(samples[4], (0,)*9)
        self.assertEqual(samples[5], (1,1,1,2,0,0,0,0,0))
        self.assertEqual(totals, dict(cycles=4, beats=1, packets=1, bytes=2,
                                      stalled=2, longest=2))

    def test_corrupted_or_missing_counter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"samples.txt"
            expected = [(0,)*9]
            for line, reason in [("", "sampled"), ("0 0", "malformed"),
                                 ("0 0 0 1 0 0 0 0 0", "bytes"),
                                 ("0 0 0 0 0 0 x 0 0", "first_fault")]:
                with self.subTest(line=line):
                    path.write_text(line)
                    with self.assertRaisesRegex(ValueError, reason):
                        verify_samples("probe", path, expected)

    def test_wrong_event_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"bus.vcd").write_text("""$scope module bench $end
$var wire 1 a clk $end
$var wire 1 b reset_n $end
$var wire 1 c tvalid $end
$var wire 1 d tready $end
$var wire 8 e tdata $end
$upscope $end
$enddefinitions $end
#0 0a 1b 1c 0d b1 e
#5 1a
#10 0a 0c
#15 1a
""")
            verify_dump("probe", root, 2, [(2,"withdrawn")], {"beats":0})
            with self.assertRaisesRegex(ValueError, "event mismatch"):
                verify_dump("probe", root, 2, [(1,"withdrawn")], {"beats":0})
