"""Loopback-only StreamScope viewer. Read a bounded tail of complete records."""
import argparse
import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent / "results" / "snapshots.jsonl"
FIELDS = set("cycles bytes beats packets stalls longest_stall first_cycle fault frame_error timed_out saturated".split())


def sample(line):
    row = json.loads(line)
    if not isinstance(row, dict) or set(row) != FIELDS:
        raise ValueError("unexpected fields")
    if any(type(n) is not int or not 0 <= n <= 0xffffffff for n in row.values()):
        raise ValueError("bad counters")
    if (row["fault"] not in (0,1,2,4,6) or row["frame_error"] > 2 or
            row["timed_out"] > 1 or row["saturated"] > 1 or
            row["longest_stall"] > row["stalls"] or row["packets"] > row["beats"] or
            row["first_cycle"] > row["cycles"] or
            bool(row["fault"]) != bool(row["first_cycle"]) or
            (not row["saturated"] and row["beats"] + row["stalls"] > row["cycles"])):
        raise ValueError("inconsistent snapshot")
    return row


def read_tail(path):
    with path.open("rb") as stream:
        start = max(0, stream.seek(0, 2) - 65536)
        stream.seek(start)
        parts = stream.read(65536).split(b"\n")
        if start:
            parts.pop(0)
        rows = [sample(line) for line in parts[:-1][-100:] if line.strip()]
        return dict(rows=rows, partial=bool(parts[-1]), stamp=str(path.stat().st_mtime_ns))


class Viewer(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(403)
            return
        if self.path == "/":
            body = (HERE / "index.html").read_bytes()
            mime = "text/html"
        elif self.path == "/trace.html":
            body = (HERE / "trace.html").read_bytes()
            mime = "text/html"
        elif self.path == "/samples":
            mime = "application/json"
            try:
                result = read_tail(self.server.source)
            except (OSError, ValueError, RecursionError):
                result = dict(error="Cannot read snapshot file. Check the path and JSON records.")
            body = json.dumps(dict(result, demo=self.server.demo, simulation=self.server.simulation)).encode()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", type=Path)
    source.add_argument("--simulate", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    opts = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", opts.port), Viewer) as server:
        server.source = opts.file or DEMO
        server.demo = opts.file is None and not opts.simulate
        server.simulation = opts.simulate
        sim = None
        if opts.simulate:
            root = HERE.parent
            server.source = root / "build/live.jsonl"
            sim = subprocess.Popen(["build/driver/Vaxis_monitor_axil","--live"], cwd=root)
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if sim is not None:
                if sim.poll() is None:
                    sim.terminate()
                sim.wait()
