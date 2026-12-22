"""Reconstruct sampled interface traffic in a portable VCD."""
import json
from pathlib import Path
from . import axi4, axil
from .analyze import analyze
from .waveform import waveform


def parser(sub):
    check = sub.add_parser("replay", help="Verify a saved failure case")
    check.add_argument("case",type=Path)
    check.add_argument("--junit",type=Path,help="Write a new JUnit XML report")
    p = sub.add_parser("repro", help="Extract a failing interface into a sampled VCD")
    p.add_argument("--protocol",choices=("axi4","axis","axil"),default="axi4")
    p.add_argument("file", type=Path)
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


def inspect(path, interface, clock, reset_n, protocol):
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
    return axi4.inspect(path,interface=interface,clock=clock,reset_n=reset_n,readback=True)


def replay(path,protocol):
    return inspect(path,"replay.bus","replay.clk","replay.reset_n",protocol)


def normalize(event, first):
    return {key:(val+first-1 if key=="edge" or key.endswith("_edge") else val)
            for key,val in event.items() if key!="time"}


def run(args):
    original = inspect(args.file,args.interface,args.clock,args.reset_n,args.protocol)
    if not original["events"]:
        raise ValueError("No finding to reproduce")
    fault = original["events"][0]
    args.output.mkdir()
    path = args.output/"trace.vcd"
    # Try a bounded number of progressively wider windows. Always fall back
    # to the full prefix when a cut loses context or creates a new finding.
    first = max(1, fault["edge"]-31)
    first = min(first, fault.get("write_response_edge",first))
    for tx in reversed(original["transactions"]):
        if tx["address_edge"] < first <= tx["response_edge"]:
            first = tx["address_edge"]
    while True:
        count = extract(args,path,first,fault["edge"])
        result = replay(path,args.protocol)
        event = next(iter(result["events"]),None)
        if event and normalize(event,first) == normalize(fault,1):
            break
        if first == 1:
            raise ValueError("Extracted trace did not reproduce the finding")
        path.unlink()
        first = max(1, fault["edge"]-count*4+1)
    manifest = dict(protocol=args.protocol,interface=args.interface,original=fault,expected=event,first_edge=first,edges=count)
    (args.output/"case.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    from .case_report import render
    (args.output/"index.html").write_text(render(manifest),encoding="utf-8")
    print(fault["kind"],"at original edge",fault["edge"],"reproduced in",count,"edges")
    return 0


def check(args):
    manifest = json.loads((args.case/"case.json").read_text(encoding="utf-8"))
    if not isinstance(manifest,dict) or not isinstance(manifest.get("expected"),dict):
        raise ValueError("Missing expected finding")
    protocol = manifest.get("protocol","axi4")
    if protocol not in ("axis","axi4","axil"):
        raise ValueError("Unknown case protocol")
    result = replay(args.case/"trace.vcd",protocol)
    actual = next(iter(result["events"]),None)
    if args.junit:
        from xml.etree import ElementTree as xml
        failed = actual != manifest["expected"]
        suite = xml.Element("testsuite", name="StreamScope replay", tests="1",
                            failures=str(int(failed)))
        case = xml.SubElement(suite,"testcase",classname=protocol,name=args.case.name)
        if failed:
            failure = xml.SubElement(case,"failure",message="Finding changed")
            failure.text = json.dumps(dict(expected=manifest["expected"],actual=actual))
        with args.junit.open("xb") as file:
            xml.ElementTree(suite).write(file,encoding="utf-8",xml_declaration=True)
    if actual != manifest["expected"]:
        print("Changed finding",actual)
        return 1
    print("Reproduced",actual["kind"],"at replay edge",actual["edge"])
    return 0
