"""Regression cases for interrupted captures and independent handshakes."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from streamscope import axi4, axil
from streamscope.__main__ import main
from streamscope.analyze import analyze
from streamscope.examples import HEADER

# Import the fixture modules without registering their TestCase classes here.
import test_wave_axi4
import test_wave_axil


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def trace(self, *rows, name="test"):
        path = self.root / (name + ".vcd")
        path.write_text(HEADER + "#0 0! 1R 1a 0b b0 c b1111 d 1e " + "".join(
            f"#{10*i+1} 0! {row} #{10*i+5} 1! " for i, row in enumerate(rows)),
            encoding="ascii")
        return path

    def test_held_unknown(self):
        for x in "xz":
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["analyze", str(self.trace(f"b{x} c")),
                                       "--require-drained", "--no-html"]), 1)
            result = analyze(self.trace("", f"b{x} c", "0a"))
            self.assertEqual(result["streams"][0]["counts"], {"unknown": 1, "withdrawn": 1})
            self.assertEqual(result["verdict"], "FAIL")
            reset = analyze(self.trace(f"b{x} c", "0R", "1R 0a"))
            self.assertEqual(reset["streams"][0]["counts"], {"unknown": 1})

    def test_known_bits_in_partial_byte(self):
        for x in "xz":
            for bit in range(8):
                for other in range(8):
                    word = list("0"*8)
                    word[bit] = "1"
                    word[other] = x
                    for rows in (("", "b"+"".join(word)+" c"), ("b"+"".join(word)+" c", "b0 c")):
                        report = analyze(self.trace(*rows))["streams"][0]
                        self.assertEqual(report["counts"].get("payload", 0), int(bit != other))

    def test_clock_conflicts(self):
        for changes in ("x! 0!", "1! 0!", "bz ! 0!", "0! b1 !"):
            with self.assertRaisesRegex(ValueError, "Conflicting clock"):
                analyze(self.trace("1b", changes))
        self.assertEqual(analyze(self.trace("1b", "0! b0 ! b1 c b10 c"))["edges"], 2)

    def test_diff_gap(self):
        for first, verdict in (("1b", "INCONCLUSIVE"), ("1b b1 c", "FAIL")):
            left = self.trace("1b", "", name="left")
            right = self.trace(first, "xb")
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["diff", str(left), str(right), "--json"]), 1)
            self.assertEqual(json.loads(out.getvalue())["verdict"], verdict)

    def test_independent_channels(self):
        for fixture, bus in ((test_wave_axi4.MemoryBus(), axi4), (test_wave_axil.Lite(), axil)):
            self.addCleanup(fixture.doCleanups)
            for read in (True, False):
                rows = ([dict(arvalid=1), dict(rvalid=1, rlast=1)] if read else
                        [dict(awvalid=1, wvalid=1, wlast=1), dict(bvalid=1)])
                for index in range(3):
                    seq = [rows[0].copy(), {}, rows[1].copy()]
                    key = "aw" if read else "ar"
                    seq[index].update({key+"valid": 1, key+"addr": 65535})
                    path = fixture.trace(*seq)
                    path.write_text(path.read_text(encoding="ascii").replace(
                        "b1111111111111111 "+key+"addr", "bx "+key+"addr"), encoding="ascii")
                    result = bus.inspect(path)
                    self.assertEqual(result["counts"], {"unknown": 1})
                    self.assertEqual(result["stats"]["reads" if read else "writes"], 1)
