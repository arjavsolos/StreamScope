"""Single-clock AXI4-Lite monitor for complete read/write captures."""
from collections import Counter, deque
import re

from .analyze import value
from .waveform import waveform


CHANNELS = dict(aw=("awaddr", "awprot"), w=("wdata", "wstrb"), b=("bresp",),
                ar=("araddr", "arprot"), r=("rdata", "rresp"))
CONTROL = {channel + suffix for channel in CHANNELS for suffix in ("valid", "ready")}
PAYLOAD = {field for fields in CHANNELS.values() for field in fields}
BURST = {"awlen", "arlen", "awburst", "arburst", "rlast", "wlast"}
REQUIRED = CONTROL | (PAYLOAD - {"awprot", "arprot"})
PATTERN = re.compile(r"(.*?)(" + "|".join(sorted(CONTROL | PAYLOAD | BURST, key=len, reverse=True)) + ")", re.I)


def buses(wave):
    groups = {}
    for path, code in wave.names.items():
        scope, _, leaf = path.rpartition(".")
        match = PATTERN.fullmatch(leaf)
        if not match:
            continue
        name = ".".join(filter(None, (scope, match[1].rstrip("_")))) or "axil"
        groups.setdefault(name, {}).setdefault(match[2].lower(), set()).add(code)
    for name, pins in groups.items():
        if REQUIRED <= pins.keys() and not BURST.intersection(pins):
            if any(len(codes) > 1 for codes in pins.values()):
                raise ValueError(f"Ambiguous AXI-Lite signals on {name}")
            yield name, {key: next(iter(codes)) for key, codes in pins.items()}


def inspect(path, *, interface=None, clock=None, reset_n=None, limit=100, depth=4096):
    with waveform(path) as wave:
        choices = dict(buses(wave))
        if interface is None and len(choices) == 1:
            interface = next(iter(choices))
        if interface not in choices or limit < 0 or depth < 1:
            raise ValueError("Choose one AXI-Lite bus, nonnegative limit and positive depth. Found "
                             + ", ".join(choices))
        pins = choices[interface]
        width = wave.widths[pins["wdata"]]
        expected = dict.fromkeys(CONTROL, 1)
        expected.update(wstrb=width//8, rdata=width, bresp=2, rresp=2, awprot=3, arprot=3)
        if width not in (32, 64) or any(wave.widths[pins[k]] != n for k,n in expected.items() if k in pins):
            raise ValueError("Invalid AXI-Lite control, response, strobe or data width")
        clk = wave.signal(clock, ("clk","aclk","s_axi_aclk","m_axi_aclk"))
        rst = wave.signal(reset_n, ("reset_n","rst_n","aresetn","s_axi_aresetn","m_axi_aresetn"), True)
        queues = {key: deque() for key in ("aw","w","ar")}
        held, events, transactions, counts = {}, [], [], Counter()
        stats = dict(active=0, reads=0, writes=0, errors=0, peak_reads=0, peak_writes=0)

        def issue(channel, kind, **details):
            counts[kind] += 1
            if len(events) < limit:
                events.append(dict(edge=edge, time=tick, channel=channel, kind=kind, **details))

        # Read and write handshakes are independent. Only discard the
        # affected direction when a channel loses alignment.
        def clear(directions=("r", "b")):
            for direction in directions:
                channels = ("ar", "r") if direction == "r" else ("aw", "w", "b")
                for channel in channels:
                    held.pop(channel, None)
                    accepted.pop(channel, None)
                    if channel in queues:
                        queues[channel].clear()

        edge = 0
        for edge, (tick, state) in enumerate(wave.edges(clk,set(pins.values()) | {rst}),1):
            accepted = {}
            if rst is not None and state.get(rst) != "1":
                if state.get(rst) != "0":
                    issue("reset","unknown")
                clear()
                continue
            stats["active"] += 1
            fields = {k:value(state.get(code,"x")) for k,code in pins.items()}
            # Inactive write lanes carry no transaction data, including X/Z.
            if fields["wvalid"] and fields["wstrb"] is not None:
                bits = state.get(pins["wdata"], "x").rjust(width, "x")
                masked = "".join(bits[i:i+8] if fields["wstrb"] & (1 << ((width-i)//8-1))
                                 else "00000000" for i in range(0, width, 8))
                fields["wdata"] = value(masked)
            uncertain = set()
            for ch, keys in CHANNELS.items():
                valid, ready = fields[ch+"valid"], fields[ch+"ready"]
                payload = {k:fields[k] for k in keys if k in fields}
                # Count observed error handshakes even if another channel loses alignment.
                if ch in ("r", "b") and valid and ready and fields[ch+"resp"] in (2, 3):
                    stats["errors"] += 1
                # A known response handshake still completes when RDATA is X/Z.
                if ch == "r" and valid and payload["rdata"] is None and ready is not None and payload["rresp"] is not None:
                    issue(ch, "unknown", signal="rdata")
                elif valid is None or (valid and (ready is None or None in payload.values())):
                    issue(ch,"unknown")
                    uncertain.add("r" if ch in ("r", "ar") else "b")
                    continue
                if ch in held:
                    if not valid:
                        issue(ch,"withdrawn")
                    elif payload != held[ch]:
                        changes = {k: [held[ch][k], v] for k, v in payload.items()
                                   if v is not None and held[ch][k] is not None and held[ch][k] != v}
                        if changes:
                            issue(ch, "changed", changes=changes)
                if valid and not ready:
                    # Keep known stalled data across an uncertain intermediate sample.
                    if ch == "r" and payload["rdata"] is None and ch in held:
                        payload["rdata"] = held[ch]["rdata"]
                    held[ch] = payload
                else:
                    held.pop(ch,None)
                if valid and ready:
                    accepted[ch] = payload
            if uncertain:
                clear(uncertain)

            # A response offer requires requests accepted on earlier clock edges.
            for ch, required, kind in (("b", ("aw","w"), "writes"), ("r", ("ar",), "reads")):
                if ch in uncertain or not fields[ch+"valid"]:
                    continue
                missing = [k for k in required if not queues[k]]
                if missing:
                    same = [k for k in missing if k in accepted]
                    absent = [k for k in missing if k not in accepted]
                    reason = "no_prior_request" if absent else "same_edge"
                    hint = (f"{ch.upper()}VALID requires earlier request handshakes. "
                            "Check response enable timing and capture start.")
                    issue(ch, "early_response", reason=reason, accepted_now=same,
                          unobserved=absent, hint=hint)
                    continue
                if ch not in accepted:
                    continue
                tx = dict(channel=ch, response_edge=edge, **accepted[ch])
                for key in required:
                    tx.update(queues[key].popleft())
                tx["cycles"] = edge - max(tx[k+"_edge"] for k in required)
                stats[kind] += 1
                response = fields[ch+"resp"]
                if response == 1:
                    issue(ch,"exclusive_response")
                if len(transactions) < limit:
                    transactions.append(tx)
            for ch, queue in queues.items():
                if ch in accepted:
                    if len(queue) >= depth:
                        raise ValueError(f"{ch} tracking depth exceeded at edge {edge}")
                    queue.append({ch+"_edge":edge, **accepted[ch]})
            stats["peak_reads"] = max(stats["peak_reads"], len(queues["ar"]))
            stats["peak_writes"] = max(stats["peak_writes"], min(len(queues["aw"]),len(queues["w"])))
        if not edge:
            raise ValueError("No known rising edges")
        return dict(name=interface, stats=stats, counts=dict(counts), events=events,
                    transactions=transactions, pending={k:len(q) for k,q in queues.items()},
                    held=sorted(held))
