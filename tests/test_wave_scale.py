import unittest
from unittest.mock import patch

from streamscope.scale import measure


class Scale(unittest.TestCase):
    def test_profiles(self):
        dense = measure(1, False)
        fabric = measure(1, True)
        self.assertGreater(dense["edges"], fabric["edges"])
        for run in (dense, fabric):
            self.assertGreaterEqual(run["bytes"], 1_000_000)
            self.assertEqual(run["fault_edge"], run["edges"])
            self.assertEqual(run["edges"], 2*run["transfers"])

    def test_space_guard(self):
        with self.assertRaises(ValueError):
            measure(0, True)
        with patch("streamscope.scale.shutil.disk_usage") as usage:
            usage.return_value.free = 50_000_000
            with self.assertRaisesRegex(ValueError, "Insufficient"):
                measure(10000, True)

    def test_packed_partial(self):
        result = measure(1, False, packed=True, partial=True)
        self.assertTrue(result["packed"])
        self.assertEqual(result["workload"], "partial")
        self.assertEqual(result["fault_edge"], result["edges"])
        with self.assertRaises(ValueError):
            measure(1, True, partial=True)
