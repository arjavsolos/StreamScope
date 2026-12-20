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
