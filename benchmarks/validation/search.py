"""Reproduce a two-interface search benchmark. Run from the repository root."""
import argparse
import json
import sqlite3
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path

from streamscope.transactions import parser, query, record, timestamp


def measure(beats=100000):
    if beats < 200:
        raise ValueError("Use at least 200 transfers per interface")
    cli = argparse.ArgumentParser()
    parser(cli.add_subparsers())
    with tempfile.TemporaryDirectory() as root:
        path = Path(root)/"search.db"
        start = time.perf_counter()
        with record(path) as writer:
            writer.db.executemany(
                "INSERT INTO beats(stream,beat,edge,tick,data,wait) VALUES(?,?,?,?,?,?)",
                ((name, i, i, timestamp(i*10), hex(i % 256), 0)
                 for i in range(1, beats+1) for name in ("a", "b")))
        result = dict(rows=beats*2, build_seconds=round(time.perf_counter()-start, 4),
                      database_bytes=path.stat().st_size, sqlite=sqlite3.sqlite_version)
        offset = beats*9//10
        with closing(sqlite3.connect(path)) as db:
            for label, flags in [("first", []), ("offset", ["--offset", str(offset)]),
                                 ("cursor", ["--after", str(offset*10), "a"])]:
                args = cli.parse_args(["transactions", str(path), "--interface", "a", *flags])
                sql, params = query(args)
                timings = []
                for _ in range(7):
                    start = time.perf_counter()
                    page = db.execute(sql, params).fetchall()
                    timings.append(time.perf_counter()-start)
                if label == "offset":
                    expected = page
                if label == "cursor" and page != expected:
                    raise RuntimeError("Cursor and offset pages differ")
                result[label+"_ms"] = round(statistics.median(timings)*1000, 4)
        return result


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True))
