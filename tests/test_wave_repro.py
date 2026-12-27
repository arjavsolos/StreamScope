from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import io
import json
import unittest
import xml.etree.ElementTree as xml

from streamscope.__main__ import main


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.wave = self.root/"input.vcd"
        self.case = self.root/"case"
        self.args = ["repro",str(self.wave),str(self.case),"--protocol","axis",
                     "--clock","top.clk","--reset-n","top.reset_n","--interface","top.m_axis"]

    def test_replay_and_changed_expectation(self):
        main(["demo",str(self.wave)])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(self.args),0)
            self.wave.unlink()
            self.assertEqual(main(["replay",str(self.case)]),0)
            manifest = self.case/"case.json"
            data = json.loads(manifest.read_text())
            self.assertEqual(data["original"]["edge"],8)
            self.assertIn("Payload",(self.case/"index.html").read_text(encoding="utf-8"))
            data["expected"]["kind"] = "withdrawn"
            manifest.write_text(json.dumps(data))
            out = self.root/"result.xml"
            self.assertEqual(main(["replay",str(self.case),"--junit",str(out)]),1)
            self.assertIsNotNone(xml.parse(out).find("testcase/failure"))

    def test_no_case_for_clean_trace(self):
        main(["demo",str(self.wave),"--clean"])
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(self.args)
        self.assertFalse(self.case.exists())

    def test_preserve_existing_directory(self):
        main(["demo",str(self.wave)])
        self.case.mkdir()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(self.args)
        self.assertFalse(list(self.case.iterdir()))

    def test_changed_trace_with_same_finding(self):
        main(["demo",str(self.wave)])
        with redirect_stdout(io.StringIO()):
            main(self.args)
            with (self.case/"trace.vcd").open("a") as f:
                f.write("\n")
            self.assertEqual(main(["replay",str(self.case)]),1)

    def test_interruption_leaves_no_case(self):
        from unittest.mock import patch
        main(["demo",str(self.wave)])
        with patch("streamscope.repro.replay",side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            main(self.args)
        self.assertEqual(list(self.root.iterdir()),[self.wave])

    def test_malformed_cases(self):
        self.case.mkdir()
        for bad in ("{","[]",'{"version":9}', '{"expected":{}}',
                    '{"expected":{"kind":"changed","edge":1,"time":1}}'):
            (self.case/"case.json").write_text(bad)
            with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as exc:
                main(["replay",str(self.case)])
            self.assertEqual(exc.exception.code,2)

    def test_inconsistent_coordinates(self):
        main(["demo", str(self.wave)])
        with redirect_stdout(io.StringIO()):
            main(self.args)
        path = self.case/"case.json"
        original = json.loads(path.read_text())
        for field, value in (("first_edge",-50), ("edges", True), ("original", {"edge":99999,"time":1})):
            path.write_text(json.dumps(dict(original, **{field:value})))
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                main(["replay", str(self.case)])
            self.assertEqual(exc.exception.code, 2)

    def test_late_failure_preserves_stall_start(self):
        from streamscope.examples import write_vcd
        idle = (1, 0, 1, 0, 15, 0)
        stall = (1, 1, 0, 0, 15, 7)
        for length, end in ((1, idle), (40, (1, 1, 1, 0, 15, 8)),
                            (70, (1, 1, 1, 1, 15, 7))):
            case = self.root / f"case-{length}"
            wave = self.root / f"input-{length}.vcd"
            write_vcd(wave, [idle]*500 + [stall]*length + [end])
            with self.subTest(length=length), redirect_stdout(io.StringIO()):
                self.assertEqual(main(["repro", str(wave), str(case), *self.args[3:]]), 0)
                data = json.loads((case/"case.json").read_text(encoding="utf-8"))
                self.assertEqual(data["original"]["edge"], 501 + length)
                self.assertLessEqual(data["first_edge"], 501)
                self.assertEqual(data["edges"], 32 if length == 1 else 128)
                self.assertIn("at edge 501.", data["original"]["diagnosis"]["evidence"])
                self.assertEqual(main(["replay", str(case)]), 0)

    def test_missing_fst_input(self):
        from unittest.mock import patch
        import sys
        from types import SimpleNamespace
        from streamscope.waveform import FST

        def unexpected_open(path):
            self.fail(f"Native reader called for {path}")

        reader = SimpleNamespace(Waveform=unexpected_open)
        with patch.dict(sys.modules, {"pywellen": reader}):
            with self.assertRaisesRegex(ValueError, "readable FST file"):
                FST(str(self.root/"missing.fst"))
        for path in (self.root/"missing.fst", self.root/"folder.FST"):
            if path.suffix == ".FST":
                path.mkdir()
            with self.subTest(path=path), patch.dict(sys.modules, {"pywellen": reader}), redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as exc:
                    main(["analyze", str(path), "--no-html"])
                self.assertEqual(exc.exception.code, 2)
                self.assertIn("readable FST file", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
