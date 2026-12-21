import unittest
from types import SimpleNamespace
from streamscope.pressure import Pressure


class PressureTest(unittest.TestCase):
    def setUp(self):
        self.ports = [SimpleNamespace(port=SimpleNamespace(name=n)) for n in "abc"]
        self.trace = Pressure("abc", self.ports, 1)

    def step(self, edge, *runs):
        for port, run in zip(self.ports, runs):
            port.run = run
        self.trace.step(edge)

    def test_overlap(self):
        self.step(20, 1, 2, 3)
        self.step(21, 2, 3, 4)
        self.step(30, 1, 1, 1)
        self.step(40, 1, 3, 2)
        self.step(50, 1, 0, 4)
        self.assertEqual(self.trace.report(), dict(stages=list("cba"), matches=2,
            simultaneous=1, source_starts=4, starts=[[18,19,20]], max_lag=2))

    def test_validation(self):
        for names in ("a", "aa", "abd"):
            with self.assertRaises(ValueError):
                Pressure(names, self.ports, 1)
        self.assertIsNone(self.trace.report()["max_lag"])
