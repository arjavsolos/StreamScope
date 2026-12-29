import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout,redirect_stderr,closing
from pathlib import Path
from streamscope.__main__ import main


class Database(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db=Path(root.name)/"test.db"
        self.wave=self.db.with_suffix(".vcd")
        main(["demo",str(self.wave)])

    def save(self):
        with redirect_stdout(io.StringIO()):
            return main(["analyze",str(self.wave),"--no-html","--db",str(self.db)])

    def query(self,*args):
        out=io.StringIO()
        with redirect_stdout(out),redirect_stderr(io.StringIO()):
            main(["transactions",str(self.db),*args])
        return list(csv.DictReader(io.StringIO(out.getvalue()),delimiter="\t"))

    def test_filters(self):
        self.save()
        self.assertEqual(len(self.query()),5)
        row,=self.query("--data","0x29","--packet","2","--start","75","--end","75","--min-wait","1")
        self.assertEqual((row["beat"],row["edge"],row["wait"]),("4","8","1"))
        self.assertEqual(len(self.query("--last")),2)
        self.assertEqual(self.query("--offset","1","--limit","1")[0]["wait"],"2")
        self.assertEqual(self.query("--interface","none"),[])

    def test_resume_same_tick_and_uint64(self):
        self.save()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE beats SET stream='a'")
            db.execute("INSERT INTO beats(stream,beat,tick,wait) SELECT 'b',beat,tick,wait FROM beats")
            db.execute("UPDATE beats SET tick=? WHERE beat=5", (str(2**64-1),))
            db.commit()
        rows = self.query("--limit", "0")
        self.assertEqual(len(rows), 10)
        for i, row in enumerate(rows):
            page = self.query("--after", row["tick"], row["stream"])
            self.assertEqual(page, rows[i+1:])
        filtered = self.query("--after", rows[0]["tick"], "a", "--interface", "b",
                              "--end", rows[0]["tick"])
        self.assertEqual(filtered, rows[1:2])
        self.assertEqual(self.query("--after", "0", "a", "--start", rows[4]["tick"]), rows[4:])
        for args in [("--after", "-1", "a"), ("--after", str(2**64), "a"),
                     ("--after", "10", "a", "--offset", "2")]:
            with self.assertRaises(SystemExit):
                self.query(*args)

    def test_deep_page_uses_bounded_sql_work(self):
        from streamscope.transactions import record, timestamp
        with record(self.db) as writer:
            writer.db.executemany("INSERT INTO beats(stream,beat,wait,tick) VALUES(?,?,0,?)",
                                  ((name,i,timestamp(i)) for i in range(10000) for name in ("a","b")))
            writer.db.execute("INSERT INTO capture VALUES('ns','clk',10000)")
        from unittest.mock import patch
        connect = sqlite3.connect

        def bounded(*args, **kwargs):
            db = connect(*args, **kwargs)
            # Abort a scan or sort. An indexed 20-row seek needs far fewer VM steps.
            db.set_progress_handler(lambda: 1, 10000)
            return db

        with patch("streamscope.transactions.sqlite3.connect", bounded):
            for flags in ([], ["--interface", "a"]):
                page = self.query("--after", "9900", "b", "--limit", "20", *flags)
                self.assertEqual(len(page), 20)
                self.assertEqual(page[0]["beat"], "9901")

    def test_csv(self):
        self.save()
        dest=self.db.with_suffix(".csv")
        self.query("--csv",str(dest),"--limit","0")
        with dest.open() as file:
            self.assertEqual(len(list(csv.DictReader(file))),5)

    def test_protect(self):
        self.save()
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            self.save()
        self.assertEqual(len(self.query()),5)

    def test_failed(self):
        self.wave.write_text("bad")
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            self.save()
        self.assertFalse(self.db.exists())

    def test_reset(self):
        from streamscope.transactions import Writer
        from types import SimpleNamespace
        with closing(sqlite3.connect(":memory:")) as db:
            from streamscope.transactions import SCHEMA
            db.executescript(SCHEMA)
            m=SimpleNamespace(port=SimpleNamespace(name="bus",pins={"tlast":1}),stats={"beats":1})
            w=Writer(db)
            beat=dict(tdata=2**127,tkeep=65535,tstrb=65535,tlast=0)
            w.sample(m,1,1,0,beat)
            w.sample(m,2,2,0,None)
            m.stats["beats"]=2
            w.sample(m,3,2**64-1,0,beat)
            self.assertEqual(db.execute("select packet,data,tick from beats where beat=2").fetchone(),
                             (2,hex(2**127),str(2**64-1)))

    def test_html(self):
        self.save()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE beats SET stream = '</script>'")
            db.commit()
        dest=self.db.with_suffix(".html")
        self.query("--html",str(dest),"--limit","0")
        html=dest.read_text(encoding="utf-8")
        self.assertEqual(html.count(r"\u003c/script>"),5)
        self.assertIn("0x29",html)


class FindingIndex(unittest.TestCase):
    def test_index_without_windows(self):
        from streamscope.examples import write_vcd
        from streamscope.transactions import protocol_window
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"capture.vcd"
            db = path.with_suffix(".db")
            write_vcd(path, [(1,1,0,0,15,1), (1,1,1,1,15,2), (1,1,1,1,15,3)])
            with redirect_stdout(io.StringIO()):
                code = main(["analyze", str(path), "--no-html", "--limit", "0",
                             "--stall-limit", "1", "--db", str(db), "--strict"])
            self.assertEqual(code, 1)
            with closing(sqlite3.connect(db)) as conn:
                events = conn.execute("SELECT edge,kind,ready,changed FROM protocol ORDER BY edge,kind")
                self.assertEqual(list(events), [(1,"stall",0,""), (2,"control",1,"tlast"),
                                                (2,"payload",1,"")])
                def window(beat):
                    return protocol_window(conn, "top.m_axis", dict(beat=beat, edge=beat+1))
                self.assertEqual([e["kind"] for e in window(1)["findings"]], ["control","payload"])
                self.assertEqual(window(2)["findings"], [])


class ExportScale(unittest.TestCase):
    def test_batch_boundaries_and_uint64(self):
        import json
        from streamscope.transactions import export_html, timestamp
        with tempfile.TemporaryDirectory() as root:
            for size in (0, 127, 128, 129, 257):
                path = Path(root)/f"{size}.html"
                rows = (("</script>", n, 1, n, timestamp(2**64-1), 0, "0xff")
                        for n in range(size))
                export_html(path, ("ns", "c</script>"), rows)
                text = path.read_text(encoding="utf-8")
                payload = text.split("const [clock,unit,rows]=", 1)[1].split(";\n", 1)[0]
                self.assertNotIn("<", payload)
                clock, scale, result = json.loads(payload)
                self.assertEqual((clock, scale), ("c</script>", "ns"))
                self.assertEqual([r[1] for r in result], list(range(size)))
                self.assertTrue(all(r[4] == str(2**64-1) for r in result))

    def test_export_limit_cleanup_and_exclusive_create(self):
        from itertools import repeat
        from streamscope.transactions import export_html
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"big.html"
            with self.assertRaisesRegex(ValueError, "50000"):
                export_html(path, ("ns","clk"), repeat(("a",1,1,1,"5"), 50001))
            self.assertFalse(path.exists())
            path.write_text("existing", encoding="ascii")
            with self.assertRaises(FileExistsError):
                export_html(path, ("ns","clk"), [])
            self.assertEqual(path.read_text(encoding="ascii"), "existing")

    def test_disposable_database_still_has_primary_lookup(self):
        from streamscope.transactions import record
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"temporary.db"
            with record(path, indexes=False) as writer:
                writer.db.execute("INSERT INTO beats(stream,beat) VALUES('a',1)")
            with closing(sqlite3.connect(path)) as db:
                indexes = list(db.execute("PRAGMA index_list(beats)"))
                self.assertEqual([row[3] for row in indexes], ["pk"])
                self.assertEqual(db.execute("SELECT beat FROM beats WHERE stream='a'").fetchone(), (1,))
