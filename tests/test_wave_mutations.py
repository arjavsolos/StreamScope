"""Exercise protocol-legal transfer changes against a known sequence."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from streamscope.__main__ import main
from streamscope.analyze import analyze
from streamscope.examples import write_vcd


def capture(path, words, noise=0):
    # Each beat is a separate three-byte packet. The fourth lane is disabled.
    rows = [(0, 0, 0, 0, 0, 0)]
    for index, word in enumerate(words):
        for _ in range(index % 3):
            rows.append((1, 1, 0, 1, 7, word))
        rows.append((1, 1, 1, 1, 7, word | noise))
    write_vcd(path, rows)


class TransferMutations(unittest.TestCase):
    def test_legal_handshakes_with_wrong_contents(self):
        words = [0x123456, 0x234567, 0x234567, 0x456789, 0xABCDEF]
        with tempfile.TemporaryDirectory() as root:
            baseline = Path(root) / "baseline.vcd"
            capture(baseline, words)
            for i, word in enumerate(words):
                for change, replacement in (
                    ("disabled", [word]), ("flip", [word ^ (1 << (i * 5))]),
                    ("drop", []), ("duplicate", [word, word]),
                ):
                    with self.subTest(change=change, index=i):
                        actual = words[:i] + replacement + words[i+1:]
                        current = Path(root) / f"{change}-{i}.vcd"
                        capture(current, actual, noise=0xFF000000)
                        self.assertEqual(analyze(current)["verdict"], "PASS")
                        with redirect_stdout(io.StringIO()) as output:
                            code = main(["diff", str(baseline), str(current), "--json"])
                        report = json.loads(output.getvalue())
                        stream, = report["streams"]
                        self.assertEqual(stream["beats"], [len(words), len(actual)])
                        self.assertFalse(stream["increased_findings"])
                        issue = stream["first_mismatch"]
                        if change == "disabled":
                            self.assertEqual(code, 0)
                            self.assertIsNone(issue)
                            continue
                        self.assertEqual((code, report["verdict"]), (1, "FAIL"))
                        self.assertTrue(issue["confirmed"])
                        # Equal consecutive words may conceal a change until a later beat.
                        common = min(len(words), len(actual))
                        index = next((j for j in range(common) if words[j] != actual[j]), common)
                        if index == common:
                            self.assertIsNone(report["first_divergence"])
                            self.assertEqual(issue["fields"], ["transfer count"])
                            self.assertIsNone(issue["baseline" if change == "duplicate" else "current"])
                        else:
                            self.assertEqual(issue["current"]["beat"], index + 1)
                            self.assertEqual(issue["baseline"]["beat"], index + 1)
                            self.assertEqual(issue["fields"], ["data"])
                            self.assertEqual(report["first_divergence"]["edge"], issue["current"]["edge"])
