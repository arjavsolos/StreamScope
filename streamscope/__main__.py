import argparse
import json
import sys
import sqlite3
from . import transactions
from pathlib import Path
from .analyze import analyze
from .waveform import waveform
from .verdict import classify


def distinct(paths):
    for i, path in enumerate(paths):
        for other in paths[:i]:
            if (path.resolve() == other.resolve() or
                    (path.exists() and other.exists() and path.samefile(other))):
                raise ValueError("Use distinct input and output paths")


def publish(path, text):
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory)/"report"
        staged.write_text(text, encoding="utf-8")
        staged.replace(path)


def main(argv=None):
    cli = argparse.ArgumentParser(prog="streamscope")
    sub = cli.add_subparsers(dest="action", required=True)
    transactions.parser(sub)
    from . import repro
    repro.parser(sub)
    app = sub.add_parser("app", help="Start a local browser workspace")
    app.add_argument("--no-open", action="store_true")
    start = sub.add_parser("quickstart", help="Run two example captures and verify the installation")
    start.add_argument("--open", action="store_true", help="Open the local walkthrough in a browser")
    pipe = sub.add_parser("pipeline", help="Find first divergence on each ordered link")
    pipe.add_argument("database", type=Path)
    pipe.add_argument("stages", nargs="+")
    pipe.add_argument("--max-latency", type=int)
    pipe.add_argument("--json", action="store_true")
    pipe.add_argument("--html", type=Path, help="Write an offline interactive pipeline report")
    pipe.add_argument("--strict", action="store_true", help="Also gate on recorded interface findings")
    example = sub.add_parser("demo", help="Write a small, reproducible VCD")
    example.add_argument("file", type=Path)
    example.add_argument("--clean", action="store_true")
    example.add_argument("--trials", type=int, default=0, help="Use synthetic stall pairs")
    waves = sub.add_parser("diff", help="Compare accepted transfers in two waveforms")
    waves.add_argument("baseline", type=Path)
    waves.add_argument("current", type=Path)
    waves.add_argument("--interface", action="append", default=[])
    waves.add_argument("--clock")
    waves.add_argument("--vhdl-states", action="store_true", help="Treat U, W, H, L and - as unknown in VCD")
    waves.add_argument("--map", type=Path)
    reset = waves.add_mutually_exclusive_group()
    reset.add_argument("--reset-high")
    reset.add_argument("--reset-n")
    reset.add_argument("--no-reset", action="store_true")
    waves.add_argument("--junit", type=Path, help="Write a new JUnit XML comparison report")
    waves.add_argument("--html", type=Path, help="Write a new offline comparison report")
    waves.add_argument("--json", action="store_true")
    waves.add_argument("--context", type=int, default=2, metavar="N",
                       help="Nearby transfers on each side of a mismatch (0-32, default 2)")
    timing = waves.add_mutually_exclusive_group()
    timing.add_argument("--strict-timing", action="store_true")
    timing.add_argument("--max-drift", type=int, metavar="CYCLES",
                        help="Maximum absolute acceptance edge or wait change per paired beat")
    diff = sub.add_parser("compare", help="Gate a comparable workload against a baseline")
    diff.add_argument("baseline", type=Path)
    diff.add_argument("current", type=Path)
    diff.add_argument("--allow-drop", type=float, default=0, help="Utilization percentage points")
    diff.add_argument("--allow-stall-growth", type=int, default=0, help="Additional consecutive cycles")
    sva = sub.add_parser("assertions", help="Generate a standalone SystemVerilog checker")
    sva.add_argument("file", type=Path)
    sva.add_argument("--interface")
    sva.add_argument("--out", type=Path, required=True)
    from .axi4 import DEFAULT_LIMIT as axi_limit
    for command, description in (("apb","Inspect a single APB3 peripheral"),
                                 ("axil","Check AXI4-Lite transfers"),
                                 ("axi4","Reconstruct AXI4 bursts by ID")):
        bus = sub.add_parser(command, help=description)
        bus.add_argument("file",type=Path)
        bus.add_argument("--interface")
        bus.add_argument("--clock")
        bus.add_argument("--reset-n")
        bus.add_argument("--json",type=Path)
        bus.add_argument("--limit",type=int,default=100)
        bus.add_argument("--strict",action="store_true")
        if command == "axi4":
            bus.add_argument("--max-readback-bytes", type=int, default=axi_limit,
                             help="Limit distinct tracked RAM bytes")
            bus.add_argument("--readback", action="store_true", help="Compare reads with observed RAM writes")
        bus.add_argument("--require-drained", action="store_true")
        if command != "apb":
            bus.add_argument("--depth", type=int, default=4096)
        bus.add_argument("--fail-on-error", action="store_true")
    listing = sub.add_parser("list", help="Discover stream names")
    listing.add_argument("file", type=Path)
    listing.add_argument("--suggest-map", type=Path, help="Write candidate generic ready/valid/data triplets")
    run = sub.add_parser("analyze", help="Check sampled AXI4-Stream offers")
    run.add_argument("file", type=Path)
    run.add_argument("--auto-detect", action="store_true", help="Default behavior")
    run.add_argument("--pressure", nargs="+", metavar="STAGE",
                     help="Trace overlapping stalls in source-to-sink order")
    run.add_argument("--clock")
    run.add_argument("--vhdl-states", action="store_true", help="Treat U, W, H, L and - as unknown in VCD")
    run.add_argument("--clock-mhz", type=float, help="Assumed active clock rate for payload MB/s")
    run.add_argument("--db",type=Path)
    run.add_argument("--map", type=Path, help="JSON interface pin mappings instead of discovery")
    run.add_argument("--track", nargs=2, action="append", default=[], metavar=("SOURCE","SINK"))
    run.add_argument("--transform", nargs=3, action="append", default=[],
                     metavar=("SOURCE","SINK","RULE"), help="ethernet, crc32, pad=N, prefix=HEX or strip=N")
    run.add_argument("--depth", type=int, default=4096)
    run.add_argument("--require-drained", action="store_true")
    resets = run.add_mutually_exclusive_group()
    resets.add_argument("--reset-n")
    resets.add_argument("--reset-high")
    resets.add_argument("--no-reset", action="store_true")
    run.add_argument("--interface", action="append", default=[])
    run.add_argument("--limit", type=int, default=100, help="Saved event windows per stream")
    run.add_argument("--stall-limit", type=int, default=0)
    run.add_argument("--packet-size", type=int, default=0)
    run.add_argument("--html", type=Path, default=Path("streamscope_report.html"))
    run.add_argument("--no-html", action="store_true")
    run.add_argument("--json", type=Path)
    run.add_argument("--require", action="append", default=[], help="Require a coverage bin on every selected interface")
    run.add_argument("--strict", action="store_true", help="Exit 1 for a failed or inconclusive capture")
    args = cli.parse_args(argv)
    try:
        if args.action == "quickstart":
            from .quickstart import run
            return run(args.open)
        if args.action == "pipeline":
            from .pipeline import run
            return run(args)
        if args.action == "transactions":
            transactions.search(args)
            return 0
        if args.action == "replay":
            return repro.check(args)
        if args.action == "repro":
            return repro.run(args)
        if args.action == "app":
            from .app import serve
            return serve(args.no_open)
        if args.action == "diff":
            from .diff import run
            return run(args)
        if args.action == "compare":
            from .regression import compare
            issues = compare(args.baseline,args.current,args.allow_drop,args.allow_stall_growth)
            for issue in issues:
                print("FAIL",issue)
            print("FAIL" if issues else "PASS")
            return int(bool(issues))
        if args.action == "assertions":
            from .assertions import generate
            code = generate(args.file,args.interface)
            with args.out.open("x",encoding="ascii") as output:
                output.write(code)
            return 0
        if args.action in ("apb", "axil", "axi4"):
            from . import apb, axil, axi4
            inspect = {"apb":apb, "axil":axil, "axi4":axi4}[args.action].inspect
            extra = {"depth":args.depth} if args.action != "apb" else {}
            if args.action == "axi4":
                extra.update(readback=args.readback, max_bytes=args.max_readback_bytes)
            result = inspect(args.file, interface=args.interface, clock=args.clock,
                             reset_n=args.reset_n, limit=args.limit, **extra)
            pending = (result["pending"] if args.action == "apb" else
                       any(result["pending"].values()) or bool(result["held"]))
            errors = result["stats"].get("errors", result["stats"].get("slave_errors", 0))
            result["verdict"] = classify(result["counts"], pending or not result["stats"]["active"],
                                         bool(errors and args.fail_on_error))
            print(result["verdict"])
            if args.json:
                distinct([args.file, args.json])
                publish(args.json, json.dumps(result, indent=2))
            print(result["name"],result["stats"],result["counts"])
            for event in result["events"][:5]:
                print(event)
            if args.action == "apb" and result["pending"]:
                print("Incomplete APB request")
                if args.require_drained:
                    return 1
            if args.action != "apb":
                print("Pending",result["pending"],"held",result["held"])
                for tx in result["transactions"][:5]:
                    print(tx)
                if args.require_drained and (any(result["pending"].values()) or result["held"]):
                    return 1
            if args.fail_on_error and errors:
                return 1
            return int(args.strict and result["verdict"] != "PASS")
        if args.action == "demo":
            from .examples import demo, inject, write_vcd
            if args.trials < 0 or args.file.suffix != ".vcd":
                raise ValueError("Use .vcd and a nonnegative trial count")
            rows = inject(args.trials,args.clean) if args.trials else demo(args.clean)
            write_vcd(args.file, rows)
            return 0
        if args.action == "list":
            with waveform(args.file) as v:
                if args.suggest_map:
                    from .discovery import suggest
                    candidates = suggest(v)
                    if not candidates:
                        raise ValueError("No generic ready/valid/data triplets found")
                    with args.suggest_map.open("x", encoding="utf-8") as target:
                        json.dump(candidates, target, indent=2)
                    for label, pins in candidates.items():
                        print(label, *pins.values())
                    print("Review these three-signal candidates before using --map. Sidebands are omitted.")
                    return 0
                from .apb import buses
                for name,pins in buses(v):
                    print(name,"APB",*pins)
                from .axi4 import buses as memory_buses
                for name,pins in memory_buses(v):
                    print(name,"AXI4",*pins)
                from .axil import buses as lite_buses
                for name,pins in lite_buses(v):
                    print(name,"AXI4-Lite",*pins)
                for p in v.ports():
                    print(p.name, p.width, "bits", *p.pins)
            return 0
        mapping = None
        if args.map:
            mapping = json.loads(args.map.read_text(encoding="utf-8"))
            if not isinstance(mapping,dict):
                raise ValueError("Mapping must be an object")
        paths = [args.file] + ([args.db] if args.db else []) + ([args.json] if args.json else []) + ([] if args.no_html else [args.html])
        if args.map:
            paths.append(args.map)
        distinct(paths)
        with transactions.record(args.db) as writer:
            report = analyze(args.file, writer=writer, vhdl_states=args.vhdl_states, pressure=args.pressure, clock_mhz=args.clock_mhz, clock=args.clock, reset_n=args.reset_n, mapping=mapping,
                         reset_high=args.reset_high, no_reset=args.no_reset,
                         interfaces=args.interface, limit=args.limit, track=args.track, transforms=args.transform, depth=args.depth,
                         stall_limit=args.stall_limit, packet_size=args.packet_size)
            for port in report["streams"]:
                for key in args.require:
                    if key not in port["coverage"]:
                        raise ValueError(f"Unsupported coverage bin {key} on {port['name']}")
                    if not port["coverage"][key]:
                        port["verdict"] = report["verdict"] = "FAIL"
            if writer:
                writer.db.executemany("INSERT INTO findings VALUES(?,?)",
                                      [(p["name"], json.dumps(p["counts"])) for p in report["streams"]])
        print(report["verdict"])
        if not args.no_html:
            from .report import render
            publish(args.html, render(report))
            print("Report", args.html)
        if args.json:
            publish(args.json, json.dumps(report, indent=2))
        print(report["edges"], "edges of", report["clock"], "· time unit", report["scale"])
        for note in report["notes"]:
            print("Note:", note)
        shown = set()
        missing = False
        for port in report["streams"]:
            s = port["stats"]
            print(port["name"], s["beats"], "beats,", s["stalled"], "stalls,", port["counts"])
            perf = port["performance"]
            rate = perf["data_bytes_per_cycle"]
            if rate is not None:
                speed = perf["payload_MB_s"]
                print(f"  {rate:.3f} data bytes/cycle", "" if speed is None else f"· {speed:.2f} MB/s at {args.clock_mhz:g} MHz")
            print(" ", perf["hint"], "Ready without VALID:", perf["ready_without_valid"])
            if s["longest"]:
                start = perf["longest_stall_start"]
                print(f"  Longest stall: {s['longest']} cycles at edges {start}–{start+s['longest']-1}")
            for key in args.require:
                if not port["coverage"][key]:
                    print("Missing coverage",port["name"],key)
                    missing = True
            for e in port["events"][:5]:
                if e["incident"] in shown:
                    continue
                shown.add(e["incident"])
                related = report["incidents"][e["incident"]]["interfaces"]
                if len(related) > 1:
                    print("  Same observation on", ", ".join(related))
                print(f"  @{e['time']} {e['kind']} — {e['detail']}")
                print("   ", e["hint"])
            if args.require_drained and (port["pending"] or port["open_packet"]):
                print("Incomplete offer or packet", port["name"])
                missing = True
        if report["pressure"]:
            flow = report["pressure"]
            print("Overlapping stalls", flow["matches"], "of", flow["source_starts"],
                  "source starts, simultaneous", flow["simultaneous"], "maximum lag", flow["max_lag"])
            print("Observed timing only.", " → ".join(flow["stages"]))
            for starts in flow["starts"][:5]:
                print("  Start edges", *starts)
        for link in report["paths"]:
            print(link["source"], "→", link["sink"], link["matched"], link.get("unit","beats"), "matched,",
                  link["pending"], "pending, mean latency", link["mean_latency"], "clocks")
            if link["first_problem"]:
                problem = link["first_problem"]
                print("Edge", problem["edge"], problem["reason"], problem["hint"])
            if "transform" in link:
                print(link["transform"],link["matched_packets"],"complete packets")
                if link["incomplete_input"]:
                    print("Incomplete input packet")
            if args.require_drained and (link["pending"] or link.get("incomplete_input")):
                return 1
        return int(missing or (args.strict and report["verdict"] != "PASS"))
    except (ValueError, OSError, EOFError, sqlite3.Error, OverflowError) as exc:
        cli.error("ERROR " + str(exc))


if __name__ == "__main__":
    sys.exit(main())
