import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from export import export
from run import DEMO, read_tail, sample


class ViewerTest(unittest.TestCase):
    def test_limits(self):
        rows = read_tail(DEMO)["rows"]
        self.assertEqual(len(rows), 4)
        for change in (dict(fault=5), dict(stalls=-1), dict(bytes=True),
                       dict(bytes=2**32), dict(first_cycle=0), dict(frame_error=3)):
            with self.assertRaises(ValueError):
                sample(json.dumps({**rows[0], **change}))

    def test_export(self):
        with TemporaryDirectory() as d:
            dest = Path(d) / "capture.html"
            self.assertEqual(export(DEMO, dest, True), 4)
            output = dest.read_text(encoding="utf-8")
            self.assertIn('const recording=[{', output)
            self.assertNotIn(str(DEMO), output)
            with self.assertRaises(FileExistsError):
                export(DEMO, dest)
            bad = Path(d) / "bad.jsonl"
            bad.write_bytes(DEMO.read_bytes() + b'{')
            with self.assertRaises(ValueError):
                export(bad, Path(d) / "incomplete.html")

    def test_tail(self):
        line = DEMO.read_bytes().splitlines()[0]
        with TemporaryDirectory() as d:
            path = Path(d) / "input"
            path.write_bytes((line+b"\n")*600 + line[:10])
            result = read_tail(path)
            self.assertTrue(result["partial"])
            self.assertEqual(len(result["rows"]), 100)
            path.write_bytes(b"")
            self.assertEqual(read_tail(path)["rows"], [])
            path.write_bytes(b"bad\n")
            with self.assertRaises(ValueError):
                read_tail(path)


if __name__ == "__main__":
    unittest.main()
