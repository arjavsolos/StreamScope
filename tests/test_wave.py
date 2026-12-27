import io
from contextlib import redirect_stdout
import unittest
from streamscope.vcd import VCD

HEADER = """$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 1 " reset_n $end
$var wire 1 a m_axis_tvalid $end
$var wire 1 b m_axis_tready $end
$var wire 16 c m_axis_tdata [15:0] $end
$var wire 2 d m_axis_tkeep $end
$var wire 1 e m_axis_tlast $end
$upscope $end
$enddefinitions $end
"""
START = '#0 $dumpvars 0! 1" 1a 0b b1 c b01 d 0e $end '


class Parser(unittest.TestCase):
    def test_clock(self):
        v = VCD(io.StringIO(HEADER + START + '#5 b11 c 1! #6 0! #10 1!'))
        self.assertEqual(v.scale, "1ns")
        self.assertEqual(next(v.ports()).name, "top.m_axis")
        self.assertEqual([(t,int(s["c"],2)) for t,s in v.edges("!", {"c"})], [(5,1),(10,3)])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            VCD(io.StringIO(HEADER[:-8]))
        with self.assertRaises(ValueError):
            list(VCD(io.StringIO(HEADER+"#10 #9")).edges("!",set()))

    def test_x_alias(self):
        header = HEADER.replace("$upscope", "$var wire 1 ! aclk $end $upscope")
        v = VCD(io.StringIO(header + START + " bx c #3 1!"))
        self.assertEqual(v.signal(None, ["clk","aclk"]), "!")
        self.assertEqual(next(v.edges("!", {"c"}))[1]["c"], "x"*16)


import gzip
import json
import tempfile
from pathlib import Path
from streamscope.analyze import analyze
from streamscope.__main__ import main


class Analysis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"design.vcd"

    def run_trace(self, rows, **options):
        text = HEADER + START
        for i, row in enumerate(rows):
            text += f"#{10*i+1} 0! {row} #{10*i+5} 1! "
        self.path.write_text(text)
        return analyze(self.path, **options)["streams"][0]

    def test_withdrawal_hint(self):
        event = self.run_trace(["", "", "0a"])["events"][0]
        self.assertEqual(event["edge"], 3)
        self.assertIn("Backpressure began at edge 1.", event["hint"])

    def test_stall_evidence_and_acceptance(self):
        port = self.run_trace([""]*7 + ["b10 c", "1b 1e"])
        data, last = [e["diagnosis"] for e in port["events"] if e["kind"] != "stall"]
        self.assertIn("edge 1.", data["evidence"])
        self.assertIn("No transfer", data["evidence"])
        self.assertIn("FIFO read pointer", data["check"])
        self.assertIn("edge 9.", last["evidence"])
        self.assertIn("accepted", last["evidence"])
        self.assertIn("TLAST generator", last["check"])
        self.assertEqual(last["category"], "Protocol violation")

    def test_control_diagnosis_uses_changed_fields(self):
        event = self.run_trace(["", "b11 d 1e 1b"])["events"][0]
        self.assertIn("TLAST generator", event["diagnosis"]["check"])
        self.assertIn("byte mask", event["diagnosis"]["check"])
        withdrawn = self.run_trace(["", "0a 1b"])["events"][0]["diagnosis"]
        self.assertIn("before the beat was accepted", withdrawn["evidence"])
        self.assertIn("VALID clear", withdrawn["check"])

    def test_thresholds_and_unknowns_are_distinct(self):
        cases = [
            (["", ""], dict(stall_limit=2), "Configured stall limit"),
            (["1b 1e"], dict(packet_size=2), "Configured packet length"),
            (["xa"], {}, "Incomplete evidence"),
        ]
        for rows, options, category in cases:
            with self.subTest(category=category):
                event = self.run_trace(rows, **options)["events"][0]
                self.assertEqual(event["diagnosis"]["category"], category)
                self.assertEqual(event["diagnosis"]["evidence"], "")
                self.assertIn(event["diagnosis"]["rule"], event["hint"])

    def test_reserved_qualifier_explanation(self):
        header = HEADER.replace("$upscope", "$var wire 2 f m_axis_tstrb $end $upscope")
        self.path.write_text(header + START + "b10 f 1b #5 1!")
        event = analyze(self.path)["streams"][0]["events"][0]
        self.assertEqual(event["kind"], "qualifier")
        self.assertIn("TKEEP low", event["diagnosis"]["rule"])

    def test_mask_diagnosis(self):
        from streamscope.diagnosis import explain
        for prefix in ("", "t"):
            hint = explain(dict(reason="Mismatch",
                expected={prefix+"keep": 1, prefix+"data": 17},
                actual={prefix+"keep": 0, prefix+"data": 0}))
            self.assertIn("TKEEP differs", hint)
            self.assertNotIn("TDATA differs", hint)

    def test_window(self):
        port = self.run_trace(["", "b100000001 c", "1b b10 c 1e", "0a"], stall_limit=2)
        self.assertEqual(port["counts"], {"stall":1,"control":1,"payload":1})
        self.assertEqual(port["events"][1]["time"], 25)
        self.assertEqual(len(port["events"][1]["window"]), 4)
        self.assertEqual(port["stats"]["bytes"], 1)
        self.assertEqual(port["stats"]["longest"], 2)
        self.assertEqual(port["stats"]["idle"], 1)

    def test_reset(self):
        p = self.run_trace(["",'0" 0a','1" 1a','0a','1a','0a'],limit=1)
        self.assertEqual(p["counts"], {"withdrawn":2})
        self.assertEqual(len(p["events"]), 1)
        self.assertEqual(p["stats"]["reset"],1)

    def test_unknown(self):
        p = self.run_trace(["bx00000001 c","bx c","b10 c 1b"])
        self.assertEqual(p["counts"], {"unknown":1})
        self.assertEqual(p["stats"]["beats"], 1)

    def test_packet(self):
        p = self.run_trace(["1b 1e","0e","","","1e"],packet_size=2)
        self.assertEqual(p["counts"], {"packet":2})

    def test_cli(self):
        self.run_trace(["","0a"])
        gz = self.path.with_suffix(".gz")
        gz.write_bytes(gzip.compress(self.path.read_bytes()))
        out = self.path.with_suffix(".json")
        self.assertEqual(main(["analyze", str(gz), "--strict", "--no-html", "--json", str(out)]),1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["edges"],2)
        self.assertEqual(main(["list", str(gz)]),0)

    def test_demo_matches_recorded_hardware(self):
        import csv
        main(["demo",str(self.path)])
        p = analyze(self.path)["streams"][0]
        with open("results/demo.csv") as file:
            last = list(csv.DictReader(file))[-1]
        for key in ("cycles","beats","bytes","packets","longest","stalled"):
            self.assertEqual(p["stats"][key], int(last["stalls" if key=="stalled" else key]))
        self.assertEqual(p["events"][0]["edge"]-1,int(last["first_cycle"]))
        self.assertEqual(p["counts"],{"payload":1,"control":1})

    def test_injections(self):
        from streamscope.examples import write_vcd, inject
        for clean in (True,False):
            write_vcd(self.path,inject(128,clean))
            p = analyze(self.path,limit=128)["streams"][0]
            self.assertEqual(p["counts"],{} if clean else {"withdrawn":32,"payload":32,"control":64})
            self.assertEqual([e["edge"] for e in p["events"]],[] if clean else list(range(2,257,2)))
            self.path.unlink()

    def test_report(self):
        from streamscope.report import render
        self.run_trace(["","0a"])
        html = self.path.with_suffix(".html")
        main(["analyze", str(self.path), "--html",str(html)])
        self.assertIn("withdrawn",html.read_text(encoding="utf-8"))
        self.assertNotIn("</script><b>",render({"name":"</script><b>"}))
        self.assertIn('"18446744073709551615"',render({"word":2**64-1}))

    def test_two_interfaces(self):
        signals = """$var wire 1 u out_tvalid $end
$var wire 1 v out_tready $end
$var wire 16 w out_tdata [15:0] $end
$var wire 2 j out_tkeep [1:0] $end
"""
        path = [("top.m_axis","top.out")]
        wave = HEADER.replace("$upscope",signals+"$upscope") + START + (
            " 1b 0u 1v b1 j #5 1! #10 0! b10 c 1u b1 w #15 1! #20 0! 0a b10 w #25 1!")
        self.path.write_text(wave)
        link = analyze(self.path,track=path)["paths"][0]
        self.assertEqual((link["matched"],link["mean_latency"],link["pending"]),(2,1,0))
        self.path.write_text(wave.replace("b10 w","b11 w"))
        bad = analyze(self.path,track=path)["paths"][0]["first_problem"]
        self.assertEqual((bad["edge"],bad["source_edge"]),(3,2))

    def test_queue(self):
        from streamscope.path import Tracker
        t = Tracker("a","b",1)
        t.step(1,False,{"x":3},{"x":3})
        t.step(2,False,{"x":3},{})
        t.step(3,True,None,None)
        self.assertEqual(t.report()["flushed"],1)
        t.step(4,False,{"x":3},{})
        t.step(5,False,{"x":4},{})
        self.assertEqual(t.report()["first_problem"]["edge"],5)

    def test_regression(self):
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__,None,None,None)
        self.run_trace(["1b 1e","1b"])
        baseline = self.path.with_suffix(".base")
        current = self.path.with_suffix(".json")
        baseline.write_text(json.dumps(analyze(self.path)))
        self.run_trace(["0b 1e","1b"])
        current.write_text(json.dumps(analyze(self.path)))
        args = ["compare",str(baseline),str(current)]
        self.assertEqual(main(args),1)
        self.assertEqual(main(args+["--allow-drop","50","--allow-stall-growth","1"]),0)
        self.run_trace(["0b","0a"])
        current.write_text(json.dumps(analyze(self.path)))
        self.assertEqual(main(args+["--allow-drop","100","--allow-stall-growth","1"]),1)

    def test_checker(self):
        self.run_trace([""])
        from streamscope.assertions import generate
        code = generate(self.path, "top.m_axis")
        self.assertIn("tkeep[1] |=> $stable(tdata[8 +: 8])",code)
        self.assertIn("tlast_hold",code)
        self.assertNotIn("byte_2:",code)

    def test_coverage(self):
        p = self.run_trace(["1e","","1b","0e","0a"])
        self.assertEqual(p["coverage"],dict(idle=1,transfer=2,stall=2,stalled_last=2,
            stall_release=1,multi_stall=1,last=1,partial=2,back_to_back=1))
        self.run_trace(["1b","1b"])
        with redirect_stdout(io.StringIO()):
            args = ["analyze",str(self.path),"--no-html","--require"]
            self.assertEqual(main(args+["transfer"]),0)
            self.assertEqual(main(args+["stall"]),1)

    def test_custom_map(self):
        self.path.write_text(HEADER.replace("m_axis_t","bus_")+START+"#5 1! #6 0! 0a #15 1!")
        mapping = {"tx":{"tdata":"top.bus_data","tready":"top.bus_ready","tvalid":"top.bus_valid"}}
        p = analyze(self.path,mapping=mapping)["streams"][0]
        self.assertEqual((p["name"],p["counts"]),("tx",{"withdrawn":1}))
        mapping["tx"]["tvalid"]="top.does_not_exist"
        with self.assertRaises(ValueError):
            analyze(self.path,mapping=mapping)

    def test_unrelated_nonbyte_bus(self):
        extra = """$var wire 1 a aux_tvalid $end
$var wire 1 b aux_tready $end
$var wire 13 f aux_tdata $end
"""
        self.path.write_text(HEADER.replace("$upscope",extra+"$upscope")+START+"#5 1!")
        result = analyze(self.path,interfaces=["top.m_axis"])
        self.assertEqual(result["streams"][0]["stats"]["stalled"],1)
        with self.assertRaises(ValueError):
            analyze(self.path,interfaces=["top.aux"])

    def test_clock_discontinuity(self):
        for unknown in ("x", "z"):
            v = VCD(io.StringIO(HEADER + START + f"#5 1! #10 {unknown}! #15 1!"))
            with self.assertRaisesRegex(ValueError, "Clock became unknown"):
                list(v.edges("!", {"a"}))

    def test_previously_enabled_lane(self):
        result = self.run_trace(["", "0d b0 c 1b"])
        self.assertEqual(result["counts"], {"control":1, "payload":1})

    def test_qualifier_assertion(self):
        from streamscope.assertions import generate
        header = HEADER.replace("$upscope", "$var wire 2 f m_axis_tstrb $end $upscope")
        self.path.write_text(header + START + "b1 f #5 1!")
        self.assertIn("tstrb & ~tkeep", generate(self.path, "top.m_axis"))

    def test_regression_kinds(self):
        self.run_trace(["0b 1e", "1b"])
        baseline, current = self.path.with_suffix(".base"), self.path.with_suffix(".json")
        report = analyze(self.path)
        for path, kind in ((baseline, "control"), (current, "payload")):
            report["streams"][0]["counts"] = {kind:1}
            path.write_text(json.dumps(report))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["compare",str(baseline),str(current)]),1)
