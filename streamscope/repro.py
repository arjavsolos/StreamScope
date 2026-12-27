"""Reconstruct sampled interface traffic in a portable VCD."""
import json
import hashlib
import re
from tempfile import TemporaryDirectory
from pathlib import Path
from . import axi4, axil
from .analyze import analyze
from .waveform import waveform


def parser(sub):
    check = sub.add_parser("replay", help="Verify a saved failure case")
    check.add_argument("case",type=Path)
    check.add_argument("--allow-legacy", action="store_true",
                       help="Allow older cases without protected original metadata")
    check.add_argument("--max-readback-bytes", type=int, default=axi4.DEFAULT_LIMIT)
    check.add_argument("--junit",type=Path,help="Write a new JUnit XML report")
    p = sub.add_parser("repro", help="Extract a failing interface into a sampled VCD")
    p.add_argument("--protocol",choices=("axi4","axis","axil"),default="axi4")
    p.add_argument("file", type=Path)
    p.add_argument("--max-readback-bytes", type=int, default=axi4.DEFAULT_LIMIT)
    p.add_argument("output", type=Path)
    p.add_argument("--interface", required=True)
    p.add_argument("--clock", required=True)
    p.add_argument("--reset-n", required=True)


def extract(args, target, first=1, last=None):
    with waveform(args.file) as wave, target.open("x", encoding="ascii") as out:
        clk = wave.signal(args.clock, ())
        rst = wave.signal(args.reset_n, ())
        if args.protocol=="axis":
            pins = next((p.pins for p in wave.ports([args.interface])),None)
        else:
            bus = axil if args.protocol=="axil" else axi4
            pins = dict(bus.buses(wave)).get(args.interface)
        if not pins:
            raise ValueError("Unknown interface")
        pins = {"reset_n":rst, **{"bus_"+k:v for k,v in pins.items()}}
        print("$timescale 1ns $end\n$scope module replay $end\n$var wire 1 ! clk $end", file=out)
        for name,code in pins.items():
            print(f"$var wire {wave.widths[code]} {name} {name} $end", file=out)
        print("$upscope $end\n$enddefinitions $end",file=out)
        previous = {}
        count = 0
        for edge,(_,state) in enumerate(wave.edges(clk,set(pins.values())),1):
            if last is not None and edge>last:
                break
            if edge<first:
                continue
            print(f"#{count*2} 0!",file=out)
            for name,code in pins.items():
                bits = state.get(code,"x")
                if previous.get(name)!=bits:
                    print(f"b{bits} {name}",file=out)
                    previous[name] = bits
            print(f"#{count*2+1} 1!",file=out)
            count += 1
        if not count:
            raise ValueError("No sampled edges")
        return count


def inspect(path, interface, clock, reset_n, protocol, max_bytes=axi4.DEFAULT_LIMIT):
    if protocol=="axis":
        report = analyze(path,interfaces=[interface],clock=clock,reset_n=reset_n,limit=1)
        events = report["streams"][0]["events"]
        return dict(events=[{k:v for k,v in e.items() if k not in ("window","hint")}
                            for e in events],transactions=[])
    if protocol=="axil":
        report = axil.inspect(path,interface=interface,clock=clock,reset_n=reset_n)
        for tx in report["transactions"]:
            tx["address_edge"] = min(tx[k] for k in ("aw_edge","ar_edge","w_edge") if k in tx)
        return report
    return axi4.inspect(path,interface=interface,clock=clock,reset_n=reset_n,readback=True,max_bytes=max_bytes)


def replay(path,protocol,max_bytes=axi4.DEFAULT_LIMIT):
    return inspect(path,"replay.bus","replay.clk","replay.reset_n",protocol,max_bytes)


def normalize(event, first):
    normalized = {key: (val+first-1 if key=="edge" or key.endswith("_edge") else val)
                  for key, val in event.items() if key!="time"}
    # The generated explanation names both the start and end of a stall.
    # Translate both coordinates so a cut inside the stall still fails.
    diagnosis = event.get("diagnosis")
    if first != 1 and isinstance(diagnosis, dict) and isinstance(diagnosis.get("evidence"), str):
        evidence = re.sub(r"\bat edge ([0-9]+)\b",
                          lambda m: f"at edge {int(m[1])+first-1}", diagnosis["evidence"])
        normalized["diagnosis"] = dict(diagnosis, evidence=evidence)
    return normalized


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda:source.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def run(args):
    target = args.output
    if target.exists() or target.is_symlink():
        raise ValueError("Choose a new case directory")
    with TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp)/"case"
        manifest = build(args,stage)
        if target.exists() or target.is_symlink():
            raise ValueError("Case directory already exists")
        stage.rename(target)
    print(manifest["original"]["kind"], "at original edge", manifest["original"]["edge"],
          "reproduced in", manifest["edges"], "edges")
    return 0


def build(args, output):
    original = inspect(args.file,args.interface,args.clock,args.reset_n,args.protocol,args.max_readback_bytes)
    if not original["events"]:
        raise ValueError("No finding to reproduce")
    fault = original["events"][0]
    output.mkdir()
    path = output/"trace.vcd"
    # Try a bounded number of progressively wider windows. Always fall back
    # to the full prefix when a cut loses context or creates a new finding.
    first = max(1, fault["edge"]-31)
    first = min(first, fault.get("write_response_edge",first))
    for tx in reversed(original["transactions"]):
        if tx["address_edge"] < first <= tx["response_edge"]:
            first = tx["address_edge"]
    while True:
        count = extract(args,path,first,fault["edge"])
        result = replay(path,args.protocol,args.max_readback_bytes)
        event = next(iter(result["events"]),None)
        if event and normalize(event,first) == normalize(fault,1):
            break
        if first == 1:
            raise ValueError("Extracted trace did not reproduce the finding")
        path.unlink()
        first = max(1, fault["edge"]-count*4+1)
    manifest = dict(version=2, trace_sha256=digest(path), protocol=args.protocol,interface=args.interface,original=fault,expected=event,first_edge=first,edges=count)
    manifest["manifest_sha256"] = fingerprint(manifest)
    (output/"case.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    from .case_report import render
    (output/"index.html").write_text(render(manifest),encoding="utf-8")
    return manifest


def fingerprint(manifest):
    fields = {k:v for k,v in manifest.items() if k != "manifest_sha256"}
    payload = json.dumps(fields, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate manifest key {key}")
        result[key] = value
    return result


def load_case(path, allow_legacy=False):
    manifest = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(manifest,dict):
        raise ValueError("Invalid case manifest")
    version = manifest.get("version",0)
    if type(version) is not int or version not in (0,1,2):
        raise ValueError("Unsupported case version")
    if version < 2 and ("manifest_sha256" in manifest or (not version and "trace_sha256" in manifest)):
        raise ValueError("Case version conflicts with integrity metadata")
    if version < 2 and not allow_legacy:
        raise ValueError("Legacy case. Regenerate or explicitly use --allow-legacy")
    if version == 2 and not re.fullmatch("[0-9a-f]{64}", str(manifest.get("manifest_sha256"))):
        raise ValueError("Missing manifest digest")
    if version and (not isinstance(manifest.get("trace_sha256"),str) or
                    not re.fullmatch("[0-9a-f]{64}", manifest["trace_sha256"])):
        raise ValueError("Missing trace digest")
    event = manifest.get("expected")
    if (not isinstance(event,dict) or not isinstance(event.get("kind"),str)
            or type(event.get("edge")) is not int or event["edge"] < 1
            or type(event.get("time")) is not int):
        raise ValueError("Invalid expected finding")
    if event["kind"]=="changed" and not event.get("changes"):
        raise ValueError("Legacy changed event lacks signal evidence. Regenerate from the source.")
    if version or "original" in manifest:
        first, count = manifest.get("first_edge"), manifest.get("edges")
        original = manifest.get("original")
        if (type(first) is not int or first < 1 or type(count) is not int or count < 1
                or not isinstance(original, dict)
                or type(original.get("time")) is not int or original["time"] < 0
                or not isinstance(manifest.get("interface"), str) or not manifest["interface"]
                or manifest.get("protocol") not in ("axis", "axil", "axi4")
                or event["edge"] != count or event["time"] != 2*count-1
                or original.get("edge") != first+count-1):
            raise ValueError("Invalid original or replay coordinates")
        for finding, start, end in ((event, 1, count), (original, first, first+count-1)):
            for key, edge in finding.items():
                if key == "edge" or key.endswith("_edge"):
                    if type(edge) is not int or not start <= edge <= end:
                        raise ValueError("Invalid event edge")
    return manifest


def check(args):
    manifest = load_case(args.case/"case.json",args.allow_legacy)
    protocol = manifest.get("protocol","axi4")
    if protocol not in ("axis","axi4","axil"):
        raise ValueError("Unknown case protocol")
    path = args.case/"trace.vcd"
    result = replay(path,protocol,args.max_readback_bytes)
    modified = bool(manifest.get("version") and digest(path)!=manifest["trace_sha256"])
    metadata_changed = manifest.get("version") == 2 and fingerprint(manifest) != manifest["manifest_sha256"]
    if manifest.get("version",0) < 2:
        print("Legacy replay. Original metadata is unverified.")
    actual = next(iter(result["events"]),None)
    # Python equality treats True and 1 as equal. Preserve JSON scalar types.
    failed = modified or metadata_changed or json.dumps(actual,sort_keys=True) != json.dumps(manifest["expected"],sort_keys=True)
    if "original" in manifest:
        normalized = normalize(manifest["expected"], manifest["first_edge"])
        original = normalize(manifest["original"], 1)
        failed |= json.dumps(normalized, sort_keys=True) != json.dumps(original, sort_keys=True)
    if args.junit:
        from xml.etree import ElementTree as xml
        suite = xml.Element("testsuite", name="StreamScope replay", tests="1",
                            failures=str(int(failed)))
        case = xml.SubElement(suite,"testcase",classname=protocol,name=args.case.name)
        if failed:
            failure = xml.SubElement(case,"failure",message="Trace changed" if modified else "Metadata changed" if metadata_changed else "Finding changed")
            failure.text = json.dumps(dict(expected=manifest["expected"],actual=actual))
        with args.junit.open("xb") as file:
            xml.ElementTree(suite).write(file,encoding="utf-8",xml_declaration=True)
    if metadata_changed:
        print("Case metadata changed")
        return 1
    if modified:
        print("Trace differs from the recorded case")
        return 1
    if failed:
        print("Changed finding",actual)
        return 1
    print("Reproduced",actual["kind"],"at replay edge",actual["edge"])
    return 0
