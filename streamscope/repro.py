"""Reconstruct sampled interface traffic in a portable VCD."""
import json
from pathlib import Path
from . import axi4
from .waveform import waveform


def parser(sub):
    p = sub.add_parser("repro", help="Extract an AXI4 interface into a sampled VCD")
    p.add_argument("file", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--interface", required=True)
    p.add_argument("--clock", required=True)
    p.add_argument("--reset-n", required=True)


def extract(args, target, first=1, last=None):
    with waveform(args.file) as wave, target.open("x", encoding="ascii") as out:
        clk = wave.signal(args.clock, ())
        rst = wave.signal(args.reset_n, ())
        pins = dict(axi4.buses(wave)).get(args.interface)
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


def inspect(path, interface, clock, reset_n):
    return axi4.inspect(path,interface=interface,clock=clock,reset_n=reset_n,readback=True)


def replay(path):
    return inspect(path,"replay.bus","replay.clk","replay.reset_n")


def run(args):
    original = inspect(args.file,args.interface,args.clock,args.reset_n)
    if not original["events"]:
        raise ValueError("No finding to reproduce")
    fault = original["events"][0]
    args.output.mkdir()
    path = args.output/"trace.vcd"
    count = extract(args,path,last=fault["edge"])
    result = replay(path)
    event = result["events"][0] if result["events"] else None
    if not event or dict(event,time=fault["time"]) != fault:
        raise ValueError("Extracted trace did not reproduce the finding")
    manifest = dict(interface=args.interface,original=fault,expected=event,edges=count)
    (args.output/"case.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    print(fault["kind"],"at original edge",fault["edge"],"reproduced in",count,"edges")
    return 0
