"""APB3 single-select phase, hold and wait-state analysis."""
from collections import Counter
import re
from .analyze import value
from .waveform import waveform


def buses(v):
    groups = {}
    for path,code in v.names.items():
        scope,_,leaf = path.rpartition(".")
        match = re.fullmatch(r"(.*?)(psel|penable|pready|paddr|pwrite|pwdata|prdata|pslverr)",leaf,re.I)
        if match:
            name = ".".join(filter(None,(scope,match[1].rstrip("_")))) or "apb"
            pins = groups.setdefault(name,{})
            if pins.setdefault(match[2].lower(),code)!=code:
                raise ValueError(f"Ambiguous APB bus {name}")
    for name,pins in groups.items():
        if {"psel","penable","pready","paddr","pwrite","pwdata"} <= pins.keys():
            for signal in ("psel","penable","pready","pwrite","pslverr"):
                if signal in pins and v.widths[pins[signal]]!=1:
                    raise ValueError(f"Expected scalar {name}.{signal}")
            yield name,pins


def inspect(path, *, interface=None, clock=None, reset_n=None, limit=100):
    with waveform(path) as v:
        choices = [(n,p) for n,p in buses(v) if interface is None or n==interface]
        if len(choices)!=1 or limit<0:
            raise ValueError("Select one APB bus and nonnegative limit. Found "+", ".join(n for n,_ in buses(v)))
        name,pins = choices[0]
        clk = v.signal(clock,("pclk","clk"))
        rst = v.signal(reset_n,("presetn","preset_n","reset_n","rst_n"),True)
        stats = dict.fromkeys(("active","reads","writes","waits","longest","slave_errors"),0)
        counts,events,transactions = Counter(),[],[]
        pending = None
        uncertain_phase = False
        wait = 0
        edge = 0

        def issue(kind):
            counts[kind] += 1
            if len(events)<limit:
                events.append(dict(edge=edge,time=time,kind=kind))

        for edge,(time,state) in enumerate(v.edges(clk,set(pins.values())|{rst}),1):
            if rst and state.get(rst)!="1":
                if state.get(rst)!="0":
                    issue("unknown reset")
                pending = None
                uncertain_phase = False
                continue
            stats["active"] += 1
            f = {k:value(state.get(c,"x")) for k,c in pins.items()}
            if f["psel"] is None:
                issue("unknown select")
                uncertain_phase = True
                pending = None
                continue
            if not f["psel"]:
                uncertain_phase = False
                if pending is not None:
                    issue("select dropped before completion")
                pending = None
                continue
            # The response remains observable even if request data is unknown.
            if f["penable"] == 1 and f["pready"] == 1 and f.get("pslverr") == 1:
                stats["slave_errors"] += 1
            offer = (f["paddr"],f["pwrite"],f["pwdata"] if f["pwrite"] else 0)
            if None in offer or f["penable"] is None:
                issue("unknown request")
                uncertain_phase = True
                pending = None
                continue
            if not f["penable"]:
                uncertain_phase = False
                if pending is not None:
                    issue("setup repeated before completion")
                pending = offer
                wait = 0
                continue
            if pending is None:
                if not uncertain_phase:
                    issue("access without setup")
                pending,wait = offer,0
            elif pending != offer:
                issue("request changed during access")
                pending = offer
            uncertain_phase = False
            if f["pready"] is None:
                issue("unknown ready")
                uncertain_phase = True
                pending = None
            elif not f["pready"]:
                wait += 1
                stats["waits"] += 1
                stats["longest"] = max(stats["longest"],wait)
            else:
                addr,write,data = offer
                error = f.get("pslverr",0)
                if error is None:
                    issue("unknown response")
                elif not error and not write and "prdata" in f and f["prdata"] is None:
                    issue("unknown read data")
                stats["writes" if write else "reads"] += 1
                if len(transactions)<limit:
                    transactions.append(dict(edge=edge,time=time,address=addr,write=write,
                                             data=data if write else f.get("prdata"),wait=wait,error=error))
                pending = None
        if not edge:
            raise ValueError("No known rising edges")
        return dict(name=name,scale=v.scale,edges=edge,stats=stats,counts=dict(counts),
                    transactions=transactions,events=events,pending=pending is not None)
