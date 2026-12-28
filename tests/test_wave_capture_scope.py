"""Coverage, discovery and diagnostics from the external waveform audit."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from streamscope.__main__ import main
from streamscope.analyze import analyze
from streamscope.app import inspect_wave
from streamscope.examples import write_vcd
from streamscope.regression import compare


class CaptureScope(unittest.TestCase):
    beat = (1, 1, 1, 1, 15, 10)
    idle = (1, 0, 1, 0, 15, 0)
    stall = (1, 1, 0, 1, 15, 10)

    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.wave = self.root / "input.vcd"

    def replace(self, old, new):
        raw = self.wave.read_text(encoding="ascii")
        self.assertIn(old, raw)
        self.wave.write_text(raw.replace(old, new), encoding="ascii")

    def test_idle_strict_and_compare(self):
        write_vcd(self.wave, [self.idle] * 3)
        report = self.root / "out.json"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["analyze", str(self.wave), "--strict", "--no-html",
                                   "--json", str(report)]), 1)
            self.assertTrue(compare(report, report))
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["verdict"], "INCONCLUSIVE")

    def test_idle_does_not_mask_failure(self):
        write_vcd(self.wave, [self.stall, self.idle])
        self.assertEqual(analyze(self.wave, limit=0)["verdict"], "FAIL")

    def test_clock_reset_and_ambiguity(self):
        write_vcd(self.wave, [(0, 1, 1, 1, 15, 0), self.beat])
        self.replace(" clk ", " ap_clk ")
        self.replace(" reset_n ", " ap_rst_n ")
        self.assertEqual(analyze(self.wave)["streams"][0]["stats"]["beats"], 1)
        self.replace("$upscope", "$var wire 1 Z ui_clk $end\n$upscope")
        with self.assertRaisesRegex(ValueError, "top.ap_clk.*top.ui_clk"):
            analyze(self.wave)
        self.assertEqual(analyze(self.wave, clock="top.ap_clk")["verdict"], "PASS")

    def test_vhdl_opt_in_and_validation(self):
        write_vcd(self.wave, [self.beat])
        self.replace("b1010 c", "bUwHl- c")
        with self.assertRaises(ValueError):
            analyze(self.wave)
        report = analyze(self.wave, vhdl_states=True)
        self.assertEqual(report["verdict"], "INCONCLUSIVE")
        self.assertEqual(report["streams"][0]["counts"], {"unknown": 1})
        self.replace("bUwHl- c", "bUq c")
        with self.assertRaises(ValueError):
            analyze(self.wave, vhdl_states=True)

    def test_vhdl_background_and_diff(self):
        write_vcd(self.wave, [self.beat])
        self.replace("$upscope", "$var wire 1 U extra $end\n$upscope")
        self.replace("#0 ", "#0 UU ")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["diff", str(self.wave), str(self.wave), "--vhdl-states"]), 0)
        self.assertTrue(any("VHDL" in n for n in analyze(self.wave, vhdl_states=True)["notes"]))

    def test_duplicate_windows_and_explicit_selection(self):
        write_vcd(self.wave, [self.stall, self.idle])
        self.replace("$upscope", """$var wire 1 a inner_tvalid $end
$var wire 1 b inner_tready $end
$var wire 32 c inner_tdata $end
$upscope""")
        result = analyze(self.wave)
        self.assertEqual(len(result["incidents"]), 1)
        self.assertEqual(set(result["incidents"][0]["interfaces"]), {"top.m_axis", "top.inner"})
        for port in result["streams"]:
            self.assertEqual(port["counts"], {"withdrawn": 1})
            self.assertEqual(port["events"][0]["incident"], 0)
        selected = inspect_wave(self.root, self.wave, {"interfaces": ["top.m_axis"]})
        self.assertEqual(selected["ports"], ["top.m_axis"])
        self.assertEqual(selected["verdict"], "FAIL")

    def test_out_of_scope_internal_fault(self):
        write_vcd(self.wave, [self.stall, self.beat])
        self.replace("$upscope", """$var wire 1 y internal_tvalid $end
$var wire 1 b internal_tready $end
$var wire 32 c internal_tdata $end
$upscope""")
        self.replace("#0 0!", "#0 0! 1y")
        self.replace("#10 0!", "#10 0! 0y")
        self.assertEqual(analyze(self.wave)["verdict"], "FAIL")
        selected = inspect_wave(self.root, self.wave, {"interfaces": ["top.m_axis"]})
        self.assertEqual(selected["verdict"], "PASS")
        self.assertEqual(selected["total"], 1)
        with self.assertRaises(ValueError):
            analyze(self.wave, interfaces=["top.missing"])

    def test_unrelated_events_on_same_edge(self):
        write_vcd(self.wave, [self.stall, self.beat])
        self.replace("$upscope", """$var wire 1 a inner_tvalid $end
$var wire 1 b inner_tready $end
$var wire 32 z inner_tdata $end
$upscope""")
        self.replace("#0 0!", "#0 0! b0 z")
        self.replace("#10 0!", "#10 0! b1 z")
        self.replace("#10 0! b1 z 1R 1a 1b b1010 c", "#10 0! b1 z 1R 1a 1b b1011 c")
        result = analyze(self.wave)
        self.assertEqual(len(result["incidents"]), 2)
        self.assertTrue(all(len(g["interfaces"]) == 1 for g in result["incidents"]))
