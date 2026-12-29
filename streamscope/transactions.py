"""Indexed, local storage for accepted AXI stream transfers."""
import csv
from itertools import islice
import json
import sqlite3
import sys
from pathlib import Path
from contextlib import contextmanager, closing, nullcontext

SCHEMA = """
CREATE TABLE capture(scale TEXT, clock TEXT, edges INTEGER);
CREATE TABLE findings(stream TEXT PRIMARY KEY, counts TEXT);
CREATE TABLE interfaces(stream TEXT PRIMARY KEY, width INTEGER, pending INTEGER);
CREATE TABLE aliases(stream TEXT PRIMARY KEY, canonical TEXT NOT NULL);
CREATE TABLE protocol(
    stream TEXT, edge INTEGER, kind TEXT, tick TEXT, detail TEXT,
    ready INTEGER, stalled INTEGER, changed TEXT,
    PRIMARY KEY(stream,edge,kind)
) WITHOUT ROWID;
CREATE TABLE boundaries(stream TEXT, edge INTEGER, reason TEXT, PRIMARY KEY(stream,edge)) WITHOUT ROWID;
CREATE TABLE beats(
    stream TEXT, beat INTEGER, packet INTEGER, edge INTEGER, tick TEXT,
    wait INTEGER, data TEXT, keep TEXT, strb TEXT, last INTEGER,
    tid TEXT, dest TEXT, user TEXT, PRIMARY KEY(stream,beat)
) WITHOUT ROWID;
"""
INDEXES = """
CREATE INDEX by_time ON beats(tick,stream);
CREATE INDEX by_stream_time ON beats(stream,tick);
CREATE INDEX by_packet ON beats(stream,packet,beat);
CREATE INDEX by_data ON beats(data,tick);
"""


def timestamp(n):
    if not 0 <= n < 2**64:
        raise ValueError("Database requires unsigned 64-bit timestamps")
    return f"{n:020d}"


def protocol_window(db, name, center):
    """Include the acceptance edge, excluding prior transfers and reset intervals."""
    edge = center["edge"]
    previous = db.execute("SELECT edge FROM beats WHERE stream=? AND beat=?",
                          (name, center["beat"] - 1)).fetchone()
    boundary = db.execute("SELECT max(edge) FROM boundaries WHERE stream=? AND edge<=?",
                          (name, edge)).fetchone()[0]
    start = max(previous[0] if previous else 0, boundary or 0) + 1
    rows = db.execute(
        "SELECT edge,kind,tick,detail FROM protocol WHERE stream=? AND edge BETWEEN ? AND ? "
        "AND kind IN ('withdrawn','control','payload','qualifier') "
        "ORDER BY edge,kind LIMIT 9", (name, start, edge)).fetchall()
    return dict(start_edge=start, truncated=len(rows) > 8,
                findings=[dict(edge=e, kind=k, tick=int(t), detail=d, edges_before=edge-e)
                          for e,k,t,d in rows[:8]])


class Writer:
    def __init__(self, db):
        self.db = db
        self.packets = {}
        self.open = set()

    def finding(self, name, kind, detail, row, stalled, changed):
        self.db.execute("INSERT INTO protocol VALUES(?,?,?,?,?,?,?,?)",
                        (name, row["edge"], kind, timestamp(row["time"]), detail,
                         row["tready"], stalled, ",".join(changed)))

    def sample(self, monitor, edge, tick, wait, fields, reset=False):
        name = monitor.port.name
        if fields is None:
            reason = "reset" if reset else "unknown"
            self.db.execute("INSERT INTO boundaries VALUES(?,?,?)", (name, edge, reason))
            if name in self.open:
                self.packets[name] += 1
                self.open.remove(name)
            return
        if not fields:
            return
        packet = None
        if "tlast" in monitor.port.pins:
            packet = self.packets.setdefault(name,1)
            if fields["tlast"]:
                self.packets[name] += 1
                self.open.discard(name)
            else:
                self.open.add(name)
        extras = [hex(fields[k]) if k in fields else None for k in ("tid","tdest","tuser")]
        self.db.execute("INSERT INTO beats VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (name,monitor.stats["beats"],packet,edge,timestamp(tick),wait,
                         hex(fields["tdata"]),hex(fields["tkeep"]),hex(fields["tstrb"]),
                         fields["tlast"],*extras))


@contextmanager
def record(path, *, indexes=True):
    if path is None:
        yield None
        return
    with path.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(path)) as db:
            db.executescript(SCHEMA)
            yield Writer(db)
            if indexes:
                db.executescript(INDEXES)
            else:
                db.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def parser(sub):
    p = sub.add_parser("transactions", help="Search captured transfers")
    p.add_argument("database", type=Path)
    p.add_argument("--interface")
    p.add_argument("--packet",type=int)
    p.add_argument("--beat",type=int)
    p.add_argument("--data",type=lambda s:int(s,0))
    p.add_argument("--last",action="store_true")
    p.add_argument("--min-wait",type=int,default=0)
    p.add_argument("--start",type=int,default=0)
    p.add_argument("--end",type=int,default=2**64-1)
    p.add_argument("--limit",type=int,default=100,help="Maximum rows, 0 for all")
    page = p.add_mutually_exclusive_group()
    page.add_argument("--offset",type=int,default=0)
    page.add_argument("--after", nargs=2, metavar=("TICK", "STREAM"),
                      help="Resume after this tick and interface in chronological order")
    export = p.add_mutually_exclusive_group()
    export.add_argument("--csv",type=Path)
    export.add_argument("--html",type=Path)


def query(args):
    if args.start>args.end or min(args.limit,args.offset,args.min_wait)<0:
        raise ValueError("Invalid time range, wait or page")
    conditions = ["tick BETWEEN ? AND ?", "wait>=?"]
    values = [timestamp(args.start), timestamp(args.end), args.min_wait]
    if args.after:
        tick, name = args.after
        cursor = timestamp(int(tick))
        # Supply a scalar lower bound too, so a deep cursor can seek even
        # when SQLite plans the BETWEEN predicate before the tuple filter.
        values[0] = max(values[0], cursor)
        conditions.append("(tick,stream) > (?,?)")
        values.extend((cursor, name))
    for column,item in (("stream",args.interface),("packet",args.packet),("beat",args.beat),
                        ("data",None if args.data is None else hex(args.data)),
                        ("last",1 if args.last else None)):
        if item is not None:
            conditions.append(column+"=?")
            values.append(item)
    sql = "SELECT * FROM beats WHERE "+" AND ".join(conditions)+" ORDER BY tick,stream LIMIT ? OFFSET ?"
    return sql, (*values, args.limit or -1, args.offset)


def export_html(path, meta, rows):
    """Write bounded batches, including for wide payloads and deep pages."""
    template = Path(__file__).with_name("table.html").read_text(encoding="utf-8")
    prefix, suffix = template.split("/*DATA*/")

    def encode(value):
        return json.dumps(value, separators=(",", ":")).replace("<", r"\u003c")

    file = path.open("x", encoding="utf-8")
    try:
        with file:
            file.write(prefix + "[" + encode(meta[1]) + "," + encode(meta[0]) + ",[")
            count = 0
            while batch := list(islice(rows, 128)):
                if count + len(batch) > 50000:
                    raise ValueError("Narrow the query to 50000 rows for HTML or use CSV")
                if count:
                    file.write(",")
                values = [(*row[:4], str(int(row[4])), *row[5:]) for row in batch]
                file.write(encode(values)[1:-1])
                count += len(batch)
            file.write("]]" + suffix)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def search(args):
    sql, params = query(args)
    uri = args.database.resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri,uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        meta = db.execute("SELECT scale,clock FROM capture").fetchone()
        if not meta:
            raise ValueError("Incomplete capture")
        print(f"Clock {meta[1]} · tick unit {meta[0]}",file=sys.stderr)
        rows = db.execute(sql, params)
        if args.html:
            export_html(args.html, meta, rows)
            return
        target = args.csv.open("x",newline="",encoding="utf-8") if args.csv else nullcontext(sys.stdout)
        with target as file:
            writer = csv.writer(file,delimiter="," if args.csv else "\t",lineterminator="\n")
            writer.writerow([c[0] for c in rows.description])
            for row in rows:
                name = row[0]
                if args.csv and name.lstrip().startswith(("=","+","-","@")):
                    name = "'"+name
                writer.writerow((name,*row[1:4],int(row[4]),*row[5:]))
