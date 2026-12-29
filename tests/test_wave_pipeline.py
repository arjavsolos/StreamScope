import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout, redirect_stderr
from pathlib import Path

from streamscope.__main__ import main
from streamscope.transactions import SCHEMA


class Pipeline(unittest.TestCase):
    def check_path(self, output, *options, extra=0):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"test.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(SCHEMA)
                db.executemany("INSERT INTO interfaces VALUES(?,8,0)", [(n,) for n in "abc"])
                db.executemany("INSERT INTO findings VALUES(?,?)",
                               [(name, json.dumps({"withdrawn": 1} if name == "c" else {})) for name in "abc"])
                for delay, (name, data) in enumerate(zip("abc", ("1234", "1234", output))):
                    if name == "c":
                        delay += extra
                    for i, value in enumerate(data, 1):
                        db.execute("INSERT INTO beats(stream,beat,data,edge,tick) VALUES(?,?,?,?,?)",
                                   (name, i, value, i+delay, str(i+delay)))
                db.commit()
            with redirect_stdout(io.StringIO()) as out:
                code = main(["pipeline", str(path), "a", "b", "c", "--json", *options])
            result = json.loads(out.getvalue())
            if "--strict" in options:
                self.assertEqual(code, 1)
                self.assertEqual(result["findings"], {"c": {"withdrawn": 1}})
            self.assertEqual(code, int(not result["passed"]))
            self.assertEqual(result["links"][0]["matched"], 4)
            return result["links"][1]["issue"]

    def test_wide_lane_evidence(self):
        from streamscope.pipeline import byte_changes
        a = dict(data=hex((0xfe << 120) | 0x1122), keep="0xffff", strb="0xfffe")
        b = dict(data=hex((0xff << 120) | 0x3344), keep="0xfffd", strb="0xffff")
        self.assertEqual(byte_changes(a, b), [dict(lane=15, expected=254, actual=255)])
        self.assertEqual(byte_changes(a, dict(b, keep="0x1")), [])
        with self.assertRaises(ValueError):
            byte_changes(a, dict(b, keep="-1"))

    def test_stage_sample_bounds(self):
        from streamscope.pipeline import attach_windows
        trace = [dict(stage="a", transfer=dict(edge=edge)) for edge in (9, 10, 17, 24, 25)]
        trace.append(dict(stage="b", transfer=None))
        window = dict(start=10, signals=[("b","tvalid"),("a","tdata")],
                      rows=[[i, False, "0", "xx01"] for i in range(15)])
        attach_windows(trace, window)
        self.assertEqual([len(item["samples"]) for item in trace[:-1]], [0, 5, 9, 5, 0])
        self.assertEqual(trace[2]["samples"][4], dict(edge=17, reset=False, tdata="xx01"))
        self.assertNotIn("samples", trace[-1])

    def test_localization(self):
        from streamscope.pipeline import localize
        def link(a, b, matched, reason):
            return dict(source=a, sink=b, matched=matched, issue=dict(reason=reason))
        links = [link("a", "b", 0, "Interrupted by reset at edge 2"),
                 link("b", "c", 8, "changed beat or alignment loss"),
                 link("c", "d", 2, "possible dropped beat")]
        self.assertEqual(localize(links)["index"], 2)
        self.assertEqual(localize(links)["beat"], 3)
        links[1]["matched"] = 2
        self.assertEqual(localize(links)["index"], 1)
        self.assertEqual(localize(links[:1])["verdict"], "INCONCLUSIVE")
        self.assertIsNone(localize([dict(issue=None)]))

    def test_alignment(self):
        self.assertIsNone(self.check_path("1234", "--max-latency", "1"))
        for data, reason in [("134", "possible dropped beat"), ("12234", "possible duplicate"),
                             ("123", "unmatched input at capture end"), ("12344", "possible duplicate"),
                             ("12345", "extra output"), ("15234", "possible inserted beat")]:
            with self.subTest(data=data):
                self.assertEqual(self.check_path(data)["reason"], reason)
        issue = self.check_path("1294")
        self.assertEqual(issue["changed"], ["data"])
        self.assertEqual(issue["actual"]["beat"], 3)

    def test_empty(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.check_path("")

    def test_latency(self):
        issue = self.check_path("1234", "--max-latency", "1", extra=1)
        self.assertEqual(issue["reason"], "latency exceeded")

    def test_strict_with_intact_data(self):
        self.assertIsNone(self.check_path("1234", "--strict"))

    def test_offline_report(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root)/"pipeline.html"
            self.check_path("123", "--html", str(target))
            text = target.read_text(encoding="utf-8")
            data = json.loads(text.split("const report=", 1)[1].split(";\n", 1)[0])
            self.assertEqual([r["stage"] for r in data["trace"]], list("abc"))
            self.assertEqual(data["trace"][0]["transfer"]["beat"], 4)
            self.assertIsNone(data["trace"][-1]["transfer"])
            self.assertEqual(data["focus"]["index"], 1)
            self.assertEqual(data["focus"]["verdict"], "INCONCLUSIVE")
            link = data["links"][1]
            self.assertIsNone(link["issue"]["actual"])
            self.assertEqual(link["context"]["expected"][-1]["beat"], 4)
            self.assertEqual(link["context"]["actual"][-1]["beat"], 3)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.check_path("1234", "--html", str(target))
            self.assertEqual(target.read_text(encoding="utf-8"), text)

    def test_reset_cannot_connect_two_beats(self):
        from streamscope.examples import write_vcd
        with tempfile.TemporaryDirectory() as tmp:
            wave, db = Path(tmp)/"bus.vcd", Path(tmp)/"run.db"
            write_vcd(wave, [(1,1,1,1,15,10), (0,0,0,0,0,0), (1,0,1,1,15,10)])
            other = """$var wire 1 q s_tvalid $end
$var wire 1 w s_tready $end
$var wire 32 y s_tdata $end
$var wire 1 l s_tlast $end
"""
            wave.write_text(wave.read_text().replace("$upscope", other+"$upscope")
                            .replace("#0 0!", "#0 0! 0q 1w b1010 y 1l")
                            .replace("#20 0!", "#20 0! 1q"))
            with redirect_stdout(io.StringIO()):
                main(["analyze", str(wave), "--no-html", "--db", str(db)])
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["pipeline", str(db), "top.m_axis", "top.s",
                                       "--strict", "--json"]),1)
            self.assertIn("reset", json.loads(out.getvalue())["links"][0]["issue"]["reason"])

    def test_reject_resized_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"widths.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(SCHEMA)
                for name, width in (("a",8), ("b",32)):
                    db.execute("INSERT INTO interfaces VALUES(?,?,0)", (name,width))
                    db.execute("INSERT INTO beats(stream,beat,edge,data) VALUES(?,1,1,'0x1')", (name,))
                db.commit()
            with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                main(["pipeline", str(path), "a", "b"])
            self.assertIn("equal widths",err.getvalue())


class MatchingStages(unittest.TestCase):
    def run_path(self, words, *flags, gap=None, latency=1):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)/"path.db"
        names = list("abcdef"[:len(words)])
        with closing(sqlite3.connect(path)) as db:
            db.executescript(SCHEMA)
            for delay, (name, values) in enumerate(zip(names, words)):
                db.execute("INSERT INTO interfaces VALUES(?,8,0)", (name,))
                for beat, value in enumerate(values, 1):
                    edge = 10 * beat + delay * latency
                    db.execute("INSERT INTO beats(stream,beat,data,edge,tick) VALUES(?,?,?,?,?)",
                               (name, beat, value, edge, str(edge)))
            if gap:
                db.execute("INSERT INTO boundaries VALUES(?,?,'unknown')", gap)
            db.commit()
        with redirect_stdout(io.StringIO()) as output:
            code = main(["pipeline", str(path), *names, *flags])
        self.assertEqual(code, 1)
        return output.getvalue()

    def test_changed_value_across_stages(self):
        words = ["123", "123", "193", "193", "123", "193"]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/"report.html"
            report = json.loads(self.run_path(words, "--json", "--html", str(target)))
            embedded = json.loads(target.read_text(encoding="utf-8").split("const report=", 1)[1].split(";\n", 1)[0])
            self.assertEqual(embedded["focus"], report["focus"])
        focus = report["focus"]
        self.assertEqual((focus["index"], focus["beat"]), (1, 2))
        self.assertEqual(focus["matching_stages"], {"input": ["a", "b"], "output": ["c", "d"]})
        self.assertIn("c → d", self.run_path(words))

    def test_unknown_limits_agreement(self):
        words = ["123", "123", "193", "193"]
        for gap, expected in [
            (("b", 15), None),
            (("a", 15), {"input": ["b"], "output": ["c", "d"]}),
            (("d", 15), {"input": ["a", "b"], "output": ["c"]}),
            (("d", 25), {"input": ["a", "b"], "output": ["c", "d"]}),
        ]:
            with self.subTest(gap=gap):
                report = json.loads(self.run_path(words, "--json", gap=gap))
                self.assertEqual(report["focus"]["matching_stages"], expected)

    def test_no_content_claim_for_latency_or_truncation(self):
        for words, flags in [(["123", "123"], ["--max-latency", "0"]), (["123", "12"], [])]:
            report = json.loads(self.run_path(words, "--json", *flags))
            self.assertIsNone(report["focus"]["matching_stages"])

    def test_swap_evidence_and_recovery(self):
        for before, after, count in [("1234", "2134", 2), ("1234", "1324", 1)]:
            with self.subTest(after=after):
                report = json.loads(self.run_path([before, after], "--json", latency=10))
                issue = report["links"][0]["issue"]
                self.assertEqual(issue["reason"], "possible adjacent swap")
                swap = issue["swap"]
                self.assertEqual(swap["following_matches"], count)
                self.assertEqual(swap["second_input"]["data"], issue["actual"]["data"])
                self.assertEqual(swap["second_output"]["data"], issue["expected"]["data"])
                self.assertEqual(report["verdict"], "FAIL")
                self.assertIn("reverse order", self.run_path([before, after], latency=10))

    def test_swap_needs_unambiguous_evidence(self):
        for before, after, gap in [("12", "21", None), ("121", "211", None),
                                   ("1234", "2139", None), ("123", "213", ("b", 35))]:
            with self.subTest(before=before, after=after):
                report = json.loads(self.run_path([before, after], "--json", gap=gap, latency=10))
                self.assertNotIn("swap", report["links"][0]["issue"])
                if before == "121":
                    self.assertEqual(report["links"][0]["issue"]["reason"], "ambiguous shift")

    def test_output_cannot_swap_with_a_future_input(self):
        report = json.loads(self.run_path(["1234", "2134"], "--json", latency=1))
        self.assertNotIn("swap", report["links"][0]["issue"])

    def test_recovery(self):
        for source, sink, kind, size, start, matched in [
            ("12345678", "125678", "loss", 2, (5, 3), 4),
            ("12345678", "12342345678", "duplication", 3, (5, 8), 4),
            ("12345678", "1299345678", "insertion", 2, (3, 5), 6),
            ("12345678", "14523678", "reorder", 4, (6, 6), 3),
            ("12345678", "13245678", "reorder", 2, (4, 4), 5),
        ]:
            with self.subTest(kind=kind, size=size):
                report = json.loads(self.run_path([source, sink], "--json", latency=40))
                link = report["links"][0]
                self.assertEqual(report["verdict"], "FAIL")
                self.assertEqual(report["focus"]["beat"], link["matched"]+1)
                alignment = link["issue"]["alignment"]
                self.assertEqual((alignment["kind"], alignment["size"]), (kind, size))
                self.assertEqual((alignment["input_beat"], alignment["output_beat"]), start)
                self.assertEqual(alignment["matched"], matched)
                self.assertNotIn("next_difference", alignment)
                self.assertEqual(alignment["stop"], "end_of_window")

    def test_next_difference_after_recovery(self):
        words = ["123456789", "1256799"]
        report = json.loads(self.run_path(words, "--json", latency=30))
        issue = report["links"][0]["issue"]
        later = issue["alignment"]["next_difference"]
        self.assertEqual((later["expected"]["beat"], later["actual"]["beat"]), (8, 6))
        self.assertEqual(issue["expected"]["beat"], 3)
        self.assertIn("next difference", self.run_path(words, latency=30))

    def test_recovery_limits(self):
        for source, sink, latency, gap in [
            ("123456", "1256", 40, None),
            ("12345678", "125678", 1, None),
            ("12345678", "125678", 30, ("b", 75)),
        ]:
            with self.subTest(latency=latency, gap=gap):
                report = json.loads(self.run_path([source, sink], "--json", latency=latency, gap=gap))
                self.assertNotIn("alignment", report["links"][0]["issue"])
        repeated = json.loads(self.run_path(["1234343434", "1343434"], "--json", latency=80))
        self.assertEqual(repeated["links"][0]["issue"]["alignment"], {"kind": "ambiguous"})

    def test_full_rotation_outweighs_a_partial_shift(self):
        report = json.loads(self.run_path(["1234567", "2341567"], "--json", latency=30))
        issue = report["links"][0]["issue"]
        self.assertEqual(issue["alignment"]["run_lengths"], [1, 3])

    def test_no_recovery_after_unknown(self):
        result = self.run_path(["12345678", "125678"], "--json", gap=("a", 5), latency=30)
        self.assertNotIn("alignment", json.loads(result)["links"][0]["issue"])

    def test_search_and_follow_bounds(self):
        from streamscope.pipeline import recovery
        def records(words, delay):
            return [(i+1, 0, i+delay, 0, 0, word) for i, word in enumerate(words)]
        source = records(range(100), 0)
        for shift in range(1, 9):
            result = recovery(source, records(range(shift, 100), 10), [])
            self.assertEqual((result["kind"], result["size"], result["matched"]), ("loss", shift, 64))
            self.assertEqual(result["stop"], "limit")
        self.assertIsNone(recovery(source, records(range(9, 100), 10), []))

    def test_alignment_report_evidence(self):
        words = ["123456789", "1256799"]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/"alignment.html"
            report = json.loads(self.run_path(words, "--json", "--html", str(target), latency=30))
            html = target.read_text(encoding="utf-8")
        embedded = json.loads(html.split("const report=", 1)[1].split(";\n", 1)[0])
        alignment = report["links"][0]["issue"]["alignment"]
        self.assertEqual(embedded["links"][0]["issue"]["alignment"], alignment)
        self.assertEqual(alignment["stop"], "difference")
        for key, beats in [("first_match", (5, 3)), ("last_match", (7, 5)), ("next_difference", (8, 6))]:
            pair = alignment[key]
            self.assertEqual((pair["expected"]["beat"], pair["actual"]["beat"]), beats)
        self.assertIn("first match at input/output edges 50 → 60", self.run_path(words, latency=30))


class StageInvestigation(unittest.TestCase):
    def inspect(self, sequence, strict=True, legacy=False):
        from streamscope.examples import write_vcd
        with tempfile.TemporaryDirectory() as root:
            wave = Path(root)/"capture.vcd"
            db, html = wave.with_suffix(".db"), wave.with_suffix(".html")
            write_vcd(wave, sequence)
            # One source transfer on the first edge, followed by idle cycles.
            raw = wave.read_text(encoding="ascii").replace("$upscope", """$var wire 1 q s_tvalid $end
$var wire 1 w s_tready $end
$var wire 32 y s_tdata $end
$var wire 1 l s_tlast $end
$upscope""").replace("#0 0!", "#0 0! 1q 1w b1010 y 1l").replace("#10 0!", "#10 0! 0q")
            wave.write_text(raw, encoding="ascii")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["analyze", str(wave), "--no-html", "--limit", "0",
                                       "--db", str(db)]), 0)
            if legacy:
                with closing(sqlite3.connect(db)) as conn:
                    conn.execute("DROP TABLE protocol")
            args = ["pipeline", str(db), "top.s", "top.m_axis"]
            if strict:
                args.append("--strict")
            with redirect_stdout(io.StringIO()) as out:
                code = main([*args, "--json", "--html", str(html)])
            report = json.loads(out.getvalue())
            self.assertEqual(code, int(not report["passed"]))
            data = html.read_text(encoding="utf-8")
            embedded = json.loads(data.split("const report=", 1)[1].split(";\n", 1)[0])
            self.assertEqual(embedded["investigation"], report["investigation"])
            return report

    def test_acceptance_finding(self):
        report = self.inspect([(1,1,0,0,15,10), (1,1,1,1,15,11)])
        control, payload = report["investigation"]["events"]
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual((control["role"], control["stage"]), ("output", "top.m_axis"))
        self.assertIn("TLAST", control["diagnosis"]["check"])
        self.assertEqual((payload["edge"], payload["tick"], payload["edges_before"]), (2,15,0))
        self.assertIn("FIFO read pointer", payload["diagnosis"]["check"])

    def test_withdrawal_without_mismatch(self):
        rows = [(1,1,0,1,15,10), (1,0,0,0,15,0), (1,1,1,1,15,10)]
        report = self.inspect(rows)
        self.assertIsNone(report["focus"])
        event, = report["investigation"]["events"]
        self.assertEqual((event["role"], event["edge"], event["kind"]), ("interface", 2, "withdrawn"))
        self.assertNotIn("edges_before", event)
        self.assertEqual(self.inspect(rows, strict=False)["verdict"], "PASS")
        legacy = self.inspect(rows, legacy=True)
        self.assertFalse(legacy["investigation"]["indexed"])
        self.assertEqual(legacy["verdict"], "FAIL")

    def test_silent_corruption_and_clean(self):
        corrupted = self.inspect([(1,1,1,1,15,11)])
        self.assertEqual(corrupted["verdict"], "FAIL")
        self.assertEqual(corrupted["investigation"]["events"], [])
        clean = self.inspect([(1,1,1,1,15,10)])
        self.assertEqual(clean["verdict"], "PASS")
        self.assertIsNone(clean["investigation"])

    def test_withdrawal_preceding_wrong_word(self):
        report = self.inspect([(1,1,0,1,15,10), (1,0,0,0,15,0), (1,1,1,1,15,11)])
        event, = report["investigation"]["events"]
        self.assertEqual((event["role"], event["edges_before"]), ("output", 1))
        self.assertEqual(event["kind"], "withdrawn")
