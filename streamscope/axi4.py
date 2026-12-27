"""Single-clock AXI4 burst metadata and handshake checker."""
from collections import Counter, deque
from itertools import chain, islice
import re

from .waveform import waveform
from .analyze import value

DEFAULT_LIMIT = 1_048_576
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


def beat_span(tx):
    """Return the first and exclusive last byte addresses for the next beat."""
    addr, size, index = tx["address"], tx["bytes_per_beat"], tx["received"]
    if tx["burst"] == 1 and index:
        addr = (addr//size + index)*size
    elif tx["burst"] == 2:
        span = size*tx["beats"]
        addr = addr//span*span + (addr+index*size)%span
    return addr, (addr//size+1)*size


def lane_value(bits, lane):
    end = len(bits)-8*lane
    return value(bits[end-8:end])


class HandshakeWindows:
    """Capture bounded, overlapping windows without retaining waveform state."""
    radius = 6

    def __init__(self):
        self.recent = deque(maxlen=self.radius + 1)
        self.samples = {}
        self.until = 0

    def sample(self, edge, state, codes):
        row = "".join(state.get(code, "x") for code in codes)
        self.recent.append((edge, row))
        if edge <= self.until:
            self.samples[edge] = row

    def mark(self, edge):
        if edge + self.radius > self.until:
            self.samples.update(self.recent)
            self.until = edge + self.radius


def inspect(path, *, interface=None, clock=None, reset_n=None, limit=100, depth=4096,
            readback=False, max_bytes=DEFAULT_LIMIT, capture=False):
    if max_bytes < 1:
        raise ValueError('Readback byte limit must be positive')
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
        memory, inflight, ambiguous = {}, Counter(), set()
        lanes = bits//8
        if readback:
            stats.update(checked_bytes=0, skipped_bytes=0)

        if capture:
            windows = HandshakeWindows()
            signals = []
            for channel in FIELDS:
                signals.extend([channel+"valid", channel+"ready"])
                if channel in ("w", "r"):
                    signals.append(channel+"last")
            codes = [pins[name] for name in signals]
            if rst:
                signals.insert(0, "reset_n")
                codes.insert(0, rst)
            addresses_left = limit

        def issue(channel,kind,**details):
            counts[kind] += 1
            if len(events)<limit:
                if capture:
                    windows.mark(edge)
                events.append(dict(edge=edge,time=tick,channel=channel,kind=kind,**details))

        # Read and write handshakes are independent. Only discard the
        # affected direction when a channel loses alignment.
        def clear(directions=("r", "b")):
            for direction in directions:
                channels = ("ar", "r") if direction == "r" else ("aw", "w", "b")
                for channel in channels:
                    held.pop(channel, None)
                    accepted.pop(channel, None)
                    offers.pop(channel, None)
                responses[direction].clear()
                pending.pop("reads" if direction == "r" else "writes", None)
                if direction == "b":
                    aw.clear()
                    data.clear()
                    memory.clear()
                    inflight.clear()
                    ambiguous.clear()

        wanted = set(pins.values()) | {rst}
        edge = 0
        for edge,(tick,state) in enumerate(wave.edges(clk,wanted),1):
            accepted, offers = {}, {}
            if capture:
                windows.sample(edge, state, codes)
            if rst and state.get(rst)!="1":
                if state.get(rst)!="0":
                    issue("reset","unknown")
                clear()
                continue
            stats["active"] += 1
            unknown = set()
            for ch,keys in FIELDS.items():
                def sample(key):
                    return value(state.get(pins[ch+key],"x"))
                valid, ready = sample("valid"), sample("ready")
                fields = {k:sample(k) for k in keys} if valid else {}
                if ch in ("r", "b") and valid and ready and fields["resp"] in (2, 3):
                    stats["errors"] += 1
                if valid is None or (valid and (ready is None or None in fields.values())):
                    issue(ch,"unknown")
                    unknown.add("r" if ch in ("r", "ar") else "b")
                    continue
                if valid and ch in ("w", "r") and (not ready or ch in held):
                    raw = state.get(pins[ch+"data"], "x").rjust(bits, "x")
                    mask = fields.get("strb", (1 << lanes)-1)
                    if ch == "r":
                        queue = responses["r"].get(fields["id"])
                        if queue and queue[0]["bytes_per_beat"] <= lanes:
                            start, end = beat_span(queue[0])
                            mask = ((1 << (end-start))-1) << (start % lanes)
                    # Only compare lanes active on both offers. Metadata changes
                    # (including WSTRB) are reported independently.
                    fields["mask"] = mask
                    payload = 0
                    while mask:
                        bit = mask & -mask
                        lane = bit.bit_length()-1
                        byte = lane_value(raw, lane)
                        if byte is None:
                            issue(ch, "unknown", signal=ch+"data", lane=lane)
                            unknown.add("r" if ch in ("r", "ar") else "b")
                            break
                        payload |= byte << (8*lane)
                        mask ^= bit
                    if mask:
                        continue
                    fields["data"] = payload
                if ch in held and fields!=held[ch]:
                    if valid:
                        old = held[ch]
                        changes = {ch+k:[old[k],v] for k,v in fields.items()
                                   if k not in ("data", "mask") and old[k] != v}
                        if "data" in fields:
                            common = old["mask"] & fields["mask"]
                            enabled = sum(255 << (8*i) for i in range(lanes) if common >> i & 1)
                            if (old["data"] ^ fields["data"]) & enabled:
                                changes[ch+"data"] = [old["data"], fields["data"]]
                        if changes:
                            issue(ch,"changed",changes=changes)
                    else:
                        issue(ch,"withdrawn")
                held.pop(ch,None)
                if valid:
                    offers[ch] = fields
                    if ready:
                        accepted[ch] = fields
                    else:
                        held[ch] = fields
            if unknown:
                clear(unknown)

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
                    tx["errors"] += 1
                if ch=="b" and readback:
                    for addr, byte in tx.pop("_bytes", {}).items():
                        inflight[addr] -= 1
                        if not inflight[addr]:
                            del inflight[addr]
                            if f["resp"]==0 and byte is not None and addr not in ambiguous:
                                memory[addr] = (byte, edge)
                            ambiguous.discard(addr)
                if ch=="r":
                    if readback and tx["bytes_per_beat"]<=lanes:
                        raw = state.get(pins["rdata"],"x").rjust(bits,"x")
                        for addr in range(*beat_span(tx)):
                            known = memory.get(addr)
                            if f["resp"] or not known or known[1]>=tx["address_edge"]:
                                stats["skipped_bytes"] += 1
                                continue
                            actual = lane_value(raw,addr%lanes)
                            stats["checked_bytes"] += 1
                            if actual != known[0]:
                                issue("r","readback" if actual is not None else "unknown_read",
                                      address=addr,id=f["id"],beat=tx["received"]+1,
                                      expected=known[0],actual=actual,write_response_edge=known[1])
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
                    if capture:
                        windows.mark(edge)
                    txs.append(dict(tx,response_edge=edge,cycles=edge-tx["address_edge"]))

            for ch,kind in (("ar","reads"),("aw","writes")):
                if ch not in accepted:
                    continue
                if capture and addresses_left:
                    windows.mark(edge)
                    addresses_left -= 1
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
                raw = state.get(pins["wdata"],"x").rjust(bits,"x") if readback else None
                data.append((edge,accepted["w"],raw))
            while data and aw:
                when,write,raw = data.popleft()
                last = write["last"]
                tx = aw[0]
                start, end = beat_span(tx)
                mask = ((1 << (end-start))-1) << (start%lanes)
                if write["strb"] & ~mask:
                    issue("w","wstrb",address=start,data_edge=when,allowed=mask,actual=write["strb"])
                if readback and tx["bytes_per_beat"]<=lanes:
                    changes = tx.setdefault("_bytes",{})
                    for addr in range(start,end):
                        if not write["strb"] >> (addr%lanes) & 1:
                            continue
                        if addr not in changes:
                            if (addr not in memory and addr not in inflight
                                    and len(memory) + len(inflight) >= max_bytes):
                                raise ValueError(f"Incomplete readback at edge {edge}. "
                                                 f"Increase --max-readback-bytes above {max_bytes}")
                            memory.pop(addr,None)
                            if inflight[addr]:
                                ambiguous.add(addr)
                            inflight[addr] += 1
                        changes[addr] = lane_value(raw,addr%lanes)
                        if changes[addr] is None:
                            issue("w","unknown_write",address=addr,data_edge=when)
                tx["received"] += 1
                if bool(last)!=(tx["received"]==tx["beats"]):
                    issue("w","wlast",id=tx["id"],beat=tx["received"],expected=tx["beats"],data_edge=when)
                if last:
                    tx["last_data_edge"] = when
                    responses["b"].setdefault(tx["id"],deque()).append(aw.popleft())
            if len(data)>depth:
                raise ValueError(f"Unpaired write data depth exceeded at edge {edge}")
        if not edge:
            raise ValueError("No known rising edges")
        queues = chain([aw], responses["b"].values(), responses["r"].values())
        outstanding = [dict(channel=t["channel"], address_edge=t["address_edge"])
                       for t in islice(chain.from_iterable(queues), limit)]
        result = dict(name=interface,edges=edge,outstanding=outstanding,stats=stats,counts=dict(counts),events=events,
                    transactions=txs,pending=dict(pending,unpaired_w=len(data)),held=sorted(held))
        if capture:
            result["wave"] = dict(signals=signals, samples=windows.samples, radius=windows.radius)
        return result
