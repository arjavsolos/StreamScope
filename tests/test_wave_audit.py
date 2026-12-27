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

    def test_uncertain_apb_completion(self):
        import test_wave_apb
        fixture = test_wave_apb.APB()
        for value in "xz":
            report = fixture.trace("", "1b "+value+"c", "1c")
            self.assertEqual(report["counts"], {"unknown ready": 1})
            self.assertEqual(report["stats"]["writes"], 1)
            report = fixture.trace("", "1b "+value+"c", "0a", "1a 1b 1c")
            self.assertEqual(report["counts"]["access without setup"], 1)

    def test_axil_uncertain_data(self):
        fixture = test_wave_axil.Lite()
        self.addCleanup(fixture.doCleanups)
        for values, changed in [([123, 255], 0), ([255, 123], 0), ([123, 255, 124], 1)]:
            wave = fixture.trace(dict(arvalid=1), *[
                dict(rvalid=1, rdata=value, rready=int(i == len(values)-1))
                for i, value in enumerate(values)])
            wave.write_text(wave.read_text(encoding="ascii").replace(
                "b11111111 rdata", "bx rdata"), encoding="ascii")
            result = axil.inspect(wave)
            self.assertEqual(result["counts"].get("changed", 0), changed)
            self.assertEqual(result["counts"]["unknown"], 1)
            self.assertEqual(result["stats"]["reads"], 1)

    def test_alias_and_regression(self):
        from streamscope.app import inspect_wave
        from streamscope.regression import compare
        from streamscope.pipeline import inspect_path
        from types import SimpleNamespace
        source, alias, sink = "top.m_axis", "top.copy", "top.sink"
        wave = self.trace("1b")
        pins = [line for line in HEADER.splitlines() if "m_axis_" in line]
        extra = "\n".join(pins).replace("m_axis_", "copy_") + "\n"
        extra += "\n".join(pins).replace("m_axis_", "sink_").replace("32 c ", "32 z ")
        wave.write_text(wave.read_text(encoding="ascii").replace(
            "$upscope", extra+"\n$upscope").replace("#0 0!", "#0 0! b0 z"), encoding="ascii")
        with self.assertRaisesRegex(ValueError, "aliases"):
            analyze(wave, track=[(source, alias)])
        with redirect_stdout(io.StringIO()):
            data = inspect_wave(self.root, wave, {})
        self.assertEqual((data["aliases"], data["total"], data["rows"]), (1, 2, 3))
        self.assertEqual(analyze(wave)["reset"], ["top.reset_n"])
        with self.assertRaisesRegex(ValueError, "aliases"):
            inspect_path(SimpleNamespace(stages=[source, alias], max_latency=None,
                                         database=self.root/"run.db", strict=True, html=None))
        baseline, current = self.root/"baseline", self.root/"current"
        def save(path, track):
            path.write_text(json.dumps(analyze(wave, track=track)), encoding="utf-8")
        track = [(source, sink)]
        save(baseline, track)
        save(current, track)
        with redirect_stdout(io.StringIO()):
            self.assertFalse(compare(baseline, current))
            save(current, [])
            self.assertTrue(compare(baseline, current))
            wave.write_text(wave.read_text(encoding="ascii").replace("b0 z", "b1 z"),
                            encoding="ascii")
            save(current, track)
            self.assertIn("failed or incomplete", compare(baseline, current)[0])
