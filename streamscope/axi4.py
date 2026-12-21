"""Single-clock AXI4 burst metadata and handshake checker."""
from collections import Counter, deque
import re

from .waveform import waveform
from .analyze import value

ADDRESS = ("id", "addr", "len", "size", "burst")
FIELDS = dict(aw=ADDRESS, ar=ADDRESS, w=("last","strb"), b=("id","resp"),
              r=("id","resp","last"))
WIDTHS = {ch+k:1 for ch in FIELDS for k in ("ready","valid")}
for ch in ("aw","ar"):
    WIDTHS.update({ch+"len":8, ch+"burst":2, ch+"size":3})
WIDTHS.update(wlast=1, rlast=1, bresp=2, rresp=2)
PINS = set(WIDTHS) | {ch+k for ch,keys in FIELDS.items() for k in keys} | {"wdata","rdata"}
PATTERN = re.compile("(.*?)("+"|".join(sorted(PINS,key=len,reverse=True))+")",re.I)


def buses(wave):
    groups = {}
    for path,code in wave.names.items():
        scope,_,leaf = path.rpartition(".")
        match = PATTERN.fullmatch(leaf)
        if match:
            label = ".".join(filter(None,(scope,match[1].rstrip("_")))) or "axi4"
            groups.setdefault(label,{}).setdefault(match[2].lower(),set()).add(code)
    for name,pins in groups.items():
        if pins.keys() == PINS:
            if any(len(codes)>1 for codes in pins.values()):
                raise ValueError(f"Ambiguous AXI4 signals on {name}")
            yield name,{k:next(iter(v)) for k,v in pins.items()}


def inspect(path, *, interface=None, clock=None, reset_n=None, limit=100, depth=4096):
    with waveform(path) as wave:
        choices = dict(buses(wave))
        if interface is None and len(choices)==1:
            interface = next(iter(choices))
        if interface not in choices or limit<0 or depth<1:
            raise ValueError("Choose one AXI4 bus, positive depth and nonnegative limit. Found "+", ".join(choices))
        pins = choices[interface]
        widths = {k:wave.widths[v] for k,v in pins.items()}
        bits = widths["wdata"]
        expected = dict(WIDTHS, wstrb=bits//8, rdata=bits, rid=widths["arid"], bid=widths["awid"])
        if bits not in (8,16,32,64,128,256,512,1024) or any(widths[k]!=n for k,n in expected.items()):
            raise ValueError("Invalid AXI4 signal widths")
        clk = wave.signal(clock,("clk","aclk","s_axi_aclk","m_axi_aclk"))
        rst = wave.signal(reset_n,("aresetn","reset_n","rst_n","s_axi_aresetn","m_axi_aresetn"),True)
        aw, data = deque(), deque()
        responses = {"r":{}, "b":{}}
        held, pending, counts = {}, Counter(), Counter()
        stats = dict(active=0, reads=0, writes=0, errors=0, peak_reads=0, peak_writes=0)
        txs, events = [], []

        def issue(channel,kind,**details):
            counts[kind] += 1
            if len(events)<limit:
                events.append(dict(edge=edge,time=tick,channel=channel,kind=kind,**details))

        def clear():
            aw.clear()
            data.clear()
            held.clear()
            pending.clear()
            for group in responses.values():
                group.clear()

        wanted = {v for k,v in pins.items() if k not in ("wdata","rdata")} | {rst}
        for edge,(tick,state) in enumerate(wave.edges(clk,wanted),1):
            if rst and state.get(rst)!="1":
                if state.get(rst)!="0":
                    issue("reset","unknown")
                clear()
                continue
            stats["active"] += 1
            accepted, offers = {}, {}
            unknown = False
            for ch,keys in FIELDS.items():
                def sample(key):
                    return value(state.get(pins[ch+key],"x"))
                valid, ready = sample("valid"), sample("ready")
                fields = {k:sample(k) for k in keys} if valid else {}
                if valid is None or (valid and (ready is None or None in fields.values())):
                    issue(ch,"unknown")
                    unknown = True
                    continue
                if ch in held and fields!=held[ch]:
                    issue(ch,"changed" if valid else "withdrawn")
                held.pop(ch,None)
                if valid:
                    offers[ch] = fields
                    if ready:
                        accepted[ch] = fields
                    else:
                        held[ch] = fields
            if unknown:
                clear()
                continue

            # Only older handshakes can authorize a response at this edge.
            for ch,kind in (("r","reads"),("b","writes")):
                if ch not in offers:
                    continue
                f = offers[ch]
                queue = responses[ch].get(f["id"])
                if not queue:
                    issue(ch,"unexpected_response",id=f["id"])
                    continue
                if ch not in accepted:
                    continue
                tx = queue[0]
                if f["resp"] >= 2:
                    stats["errors"] += 1
                    tx["errors"] += 1
                if ch=="r":
                    tx["received"] += 1
                    if bool(f["last"]) != (tx["received"]==tx["beats"]):
                        issue(ch,"rlast",id=f["id"],beat=tx["received"],expected=tx["beats"])
                    if not f["last"]:
                        continue
                queue.popleft()
                if not queue:
                    del responses[ch][f["id"]]
                pending[kind] -= 1
                stats[kind] += 1
                if len(txs)<limit:
                    txs.append(dict(tx,response_edge=edge,cycles=edge-tx["address_edge"]))

            for ch,kind in (("ar","reads"),("aw","writes")):
                if ch not in accepted:
                    continue
                f = accepted[ch]
                n, size, burst, addr = f["len"]+1, 1<<f["size"], f["burst"], f["addr"]
                if size>bits//8:
                    issue(ch,"oversize")
                if burst==3 or (burst==0 and n>16) or (burst==2 and (n not in (2,4,8,16) or addr%size)):
                    issue(ch,"invalid_burst")
                if burst==1 and (addr//size*size)%4096+n*size>4096:
                    issue(ch,"boundary_4k")
                tx = dict(channel=ch,id=f["id"],address=addr,address_edge=edge,
                          beats=n,bytes_per_beat=size,burst=burst,received=0,errors=0)
                pending[kind] += 1
                stats["peak_"+kind] = max(stats["peak_"+kind],pending[kind])
                if pending[kind]>depth:
                    raise ValueError(f"AXI4 {kind} depth exceeded at edge {edge}")
                if ch=="ar":
                    responses["r"].setdefault(f["id"],deque()).append(tx)
                else:
                    aw.append(tx)
            # AXI4 write data has no ID. Pair it in address order even when W leads AW.
            if "w" in accepted:
                data.append((edge,accepted["w"]["last"]))
            while data and aw:
                when,last = data.popleft()
                tx = aw[0]
                tx["received"] += 1
                if bool(last)!=(tx["received"]==tx["beats"]):
                    issue("w","wlast",id=tx["id"],beat=tx["received"],expected=tx["beats"],data_edge=when)
                if last:
                    tx["last_data_edge"] = when
                    responses["b"].setdefault(tx["id"],deque()).append(aw.popleft())
            if len(data)>depth:
                raise ValueError(f"Unpaired write data depth exceeded at edge {edge}")
        return dict(name=interface,stats=stats,counts=dict(counts),events=events,
                    transactions=txs,pending=dict(pending,unpaired_w=len(data)),held=sorted(held))
