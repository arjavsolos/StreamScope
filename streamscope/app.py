"""Single-user loopback workspace. Retain no uploaded files between requests."""
import json
import secrets
import sqlite3
import tempfile
import webbrowser
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import unquote

from . import transactions
from .analyze import analyze
from .examples import demo, write_vcd, write_pipeline_demo, PIPELINE_STAGES
from .report import render
from .verdict import classify

LIMIT = 100 * 1024**2


def memory_links(transactions, events):
    """Map saved byte findings to burst indices in the completion-ordered report."""
    from bisect import bisect_left

    writes, reads = {}, {}
    for index, tx in enumerate(transactions):
        if tx["channel"] == "aw":
            writes[tx["response_edge"]] = index
        else:
            reads.setdefault(tx["id"], []).append((tx["response_edge"], index))

    links = {}
    for index, event in enumerate(events):
        if event["kind"] not in ("readback", "unknown_read"):
            continue
        # Shared IDs complete in order. Only the earliest completion at or
        # after this beat can own it, even when address ranges overlap.
        queue = reads.get(event["id"], [])
        pos = bisect_left(queue, (event["edge"],))
        read = queue[pos][1] if pos < len(queue) else None
        if read is not None and transactions[read]["address_edge"] >= event["edge"]:
            read = None
        links[index] = dict(read=read, write=writes.get(event["write_response_edge"]))
    return links


def inspect_wave(root, wave, options):
    from .__main__ import main
    if options.get("memory"):
        from .axi4 import inspect
        result = inspect(wave, interface=options.get("bus") or None,
                         clock=options.get("clock") or None, reset_n=options.get("reset_n") or None,
                         readback=bool(options.get("readback")), limit=2000, capture=True)
        result["links"] = memory_links(result["transactions"], result["events"])
        stats = result["stats"]
        result["verdict"] = classify(result["counts"], not stats["active"] or
                                     any(result["pending"].values()) or bool(result["held"]),
                                     bool(stats["errors"]))
        return dict(verdict=result["verdict"], reports={"Memory": render(result, "memory.html")}, ports=[result["name"]],
                    total=stats["reads"]+stats["writes"], findings=sum(result["counts"].values()))
    db = root/"run.db"
    stages = options.get("stages", [])
    if not isinstance(stages, list) or not all(isinstance(s, str) for s in stages):
        raise ValueError("Invalid stage names")
    budget = options.get("max_latency")
    if budget is not None and (type(budget) is not int or not 0 <= budget <= 2**53-1):
        raise ValueError("Use a nonnegative whole number of cycles for the latency limit")
    interfaces = options.get("interfaces", [])
    if not isinstance(interfaces, list) or not all(isinstance(s, str) and s.strip() for s in interfaces):
        raise ValueError("Provide full interface names")
    if options.get("reset_high") and options.get("stream_reset_n"):
        raise ValueError("Specify only one stream reset polarity")
    mapping = None
    if options.get("generic"):
        from .discovery import suggest
        from .waveform import waveform
        with waveform(wave) as trace:
            mapping = suggest(trace)
    with transactions.record(db) as writer:
        result = analyze(wave, writer=writer, clock=options.get("clock") or None,
                         reset_high=options.get("reset_high") or None,
                         reset_n=options.get("stream_reset_n") or None,
                         interfaces=interfaces, vhdl_states=options.get("vhdl_states") is True,
                         mapping=mapping, limit=30, wave_start=options.get("start", 1))
        writer.db.executemany("INSERT INTO findings VALUES(?,?)",
                              [(p["name"], json.dumps(p["counts"])) for p in result["streams"]])

    ports = result["streams"]
    distinct = [p for p in ports if "alias_of" not in p]
    total = sum(p["stats"]["beats"] for p in distinct)
    reports = {"Diagnostics": render(result)}
    table = root/"transactions.html"
    main(["transactions", str(db), "--limit", "50000", "--html", str(table)])
    reports["Transactions"] = table.read_text(encoding="utf-8")
    pipeline_verdict = None
    if stages:
        from .pipeline import inspect_path
        target = root/"pipeline.html"
        args = SimpleNamespace(database=db, stages=stages, max_latency=budget, strict=True, html=target)
        pipeline_verdict = inspect_path(args, result["window"])["verdict"]
        reports["Pipeline"] = target.read_text(encoding="utf-8")
    states = (result["verdict"], pipeline_verdict)
    overall = next(state for state in ("FAIL", "INCONCLUSIVE", "PASS") if state in states)
    return dict(verdict=overall, interface_verdict=result["verdict"], pipeline_verdict=pipeline_verdict,
                reports=reports, stages=stages, ports=[p["name"] for p in distinct],
                aliases=len(ports)-len(distinct), rows=sum(p["stats"]["beats"] for p in ports), total=total,
                edges=result["edges"], findings=sum(sum(p["counts"].values()) for p in distinct))


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def allowed(self):
        return self.headers.get("Host") == self.server.host and self.path == "/"

    def reply(self, data, mime="application/json", status=200):
        body = data.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.allowed():
            return self.send_error(404)
        page = Path(__file__).with_name("app.html").read_text(encoding="utf-8")
        self.reply(page.replace("TOKEN_HERE", self.server.token), "text/html")

    def do_POST(self):
        if not self.allowed() or self.headers.get("X-Session") != self.server.token:
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            options = json.loads(unquote(self.headers.get("X-Options", "{}")))
            if not isinstance(options, dict) or not 0 <= size <= LIMIT:
                raise ValueError("Choose a VCD up to 100 MiB")
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                wave = root/"input.vcd"
                if options.get("demo") == "pipeline":
                    write_pipeline_demo(wave)
                    options.setdefault("stages", PIPELINE_STAGES)
                elif options.get("demo"):
                    write_vcd(wave, demo())
                else:
                    with wave.open("wb") as output:
                        while size:
                            chunk = self.rfile.read(min(size, 1048576))
                            if not chunk:
                                raise ValueError("Incomplete transfer")
                            output.write(chunk)
                            size -= len(chunk)
                result = inspect_wave(root, wave, options)
        except SystemExit:
            return self.reply(json.dumps({"error":"Check that each stage has accepted transfers."}), status=400)
        except (ValueError, OSError, EOFError, sqlite3.Error, TypeError, OverflowError) as exc:
            return self.reply(json.dumps({"error":str(exc)}), status=400)
        self.reply(json.dumps(result))


def server():
    http = HTTPServer(("127.0.0.1", 0), Handler)
    http.host = "127.0.0.1:"+str(http.server_port)
    http.token = secrets.token_hex(24)
    return http


def serve(no_open):
    with server() as http:
        url = "http://"+http.host+"/"
        print("StreamScope", url, "· Ctrl+C to stop", flush=True)
        if not no_open:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
