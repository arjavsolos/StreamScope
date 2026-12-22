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
