import unittest

from benchmarks.validation.generated import run, trial


class GeneratedValidation(unittest.TestCase):
    def test_seeded_matrix(self):
        result = run(413, 10)
        self.assertEqual(result["total"], 80)
        self.assertEqual(result["clean"], 30)
        self.assertEqual(result["injected"], 40)
        self.assertEqual(result["inconclusive"], 10)

    def test_masked_controls_change_only_disabled_lanes(self):
        for seed in range(10):
            lanes, rows, _ = trial(seed, "masked_noise")
            release, = [i for i in range(1, len(rows))
                        if rows[i-1][1:3] == (1, 0) and rows[i][1:3] == (1, 1)]
            change = rows[release-1][-1] ^ rows[release][-1]
            self.assertNotEqual(change, 0)
            for lane in range(lanes):
                if rows[release][4] & (1 << lane):
                    self.assertEqual(change & (255 << (8 * lane)), 0)
