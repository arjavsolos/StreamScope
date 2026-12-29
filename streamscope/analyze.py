"""Single-clock stream diagnostics. Keep only bounded fault windows."""
from math import isfinite
from functools import lru_cache
from hashlib import sha256
from .verdict import classify, verdict
from collections import Counter, deque
from .waveform import waveform
from .diagnosis import explain, explain_stream


def value(bits):
    if bits == "0":
        return 0
    if bits == "1":
        return 1
    return None if "x" in bits or "z" in bits else int(bits, 2)


@lru_cache(maxsize=32)
def byte_mask(active):
    """Expand each enabled lane into eight bits, keeping lane zero at the LSB."""
    return int.from_bytes(format(active, "b").encode("ascii").translate(_EXPAND), "big")


_EXPAND = bytes.maketrans(b"01", bytes((0, 255)))


def decode(port, state):
    fields = {k: value(state.get(code, "x")) for k, code in port.pins.items() if k != "tdata"}
    fields.setdefault("tkeep", (1 << (port.width//8))-1)
    fields.setdefault("tstrb", fields["tkeep"])
    fields.setdefault("tlast", 0)
    active = (fields["tkeep"] or 0) & (fields["tstrb"] or 0)
    data = state.get(port.pins["tdata"], "x").rjust(port.width, "x")
    word = value(data)
    if active == (1 << (port.width//8))-1:
        fields["tdata"] = word
        return fields
    if word is not None:
        fields["tdata"] = word & byte_mask(active)
        return fields
    # Disabled lanes can contain unknowns. Inspect only enabled bytes.
    lanes = [value(data[-8*(i+1):len(data)-8*i]) if active >> i & 1 else 0
             for i in range(port.width//8)]
    fields["tdata"] = None if None in lanes else sum(b << (8*i) for i,b in enumerate(lanes))
    return fields


class Monitor:
    def __init__(self, port, limit, stall_limit, packet_size, on_finding=None, writer=None):
        self.writer = writer
        self.on_finding = on_finding
        self.port, self.limit = port, limit
        self.controls = tuple(k for k in dict.fromkeys((*port.pins, "tstrb"))
                              if k not in ("tready", "tdata", "tvalid"))
        self.stall_limit, self.packet_size = stall_limit, packet_size
        self.stats = dict.fromkeys("cycles beats bytes packets stalled longest idle unknown reset".split(), 0)
        self.coverage = dict.fromkeys(("idle","transfer","back_to_back","stall","stall_release","multi_stall"),0)
        if "tlast" in port.pins:
            self.coverage.update(last=0, stalled_last=0)
        if "tkeep" in port.pins:
            self.coverage.update(partial=0)
        self.data_bytes = self.ready_idle = self.stall_runs = 0
        self.longest_start = None
        self.totals = Counter()
        self.events = []
        self.history = deque(maxlen=4)
        self.pending = []
        self.run = self.length = 0
        self.held = None

    def emit(self, kind, detail, row, changed=()):
        self.totals[kind] += 1
        if self.writer is not None:
            self.writer.finding(self.port.name, kind, detail, row, self.run, changed)
        if self.on_finding is not None:
            self.on_finding(self.port.name, row["edge"], kind, row["time"], detail)
        if len(self.events) < self.limit:
            diagnosis = explain_stream(kind, row, self.run, changed)
            hint = " ".join(diagnosis[k] for k in ("evidence", "rule", "check") if diagnosis[k])
            event = dict(kind=kind, detail=detail, hint=hint, diagnosis=diagnosis,
                         time=row["time"], edge=row["edge"], window=[*self.history, row])
            self.events.append(event)
            self.pending.append(event)

    def clear(self):
        self.run = self.length = 0
        self.held = None
        self.history.clear()
        self.pending.clear()

    def check_held(self, state, row):
        old = self.held
        changed = [k for k in self.controls if old[k] is not None
                   and row[k] is not None and row[k] != old[k]]
        if changed:
            detail = ", ".join(f"{k.upper()} {old[k]} → {row[k]}" for k in changed)
            self.emit("control", detail, row, changed)

        active = (old["tkeep"] or 0) & (old["tstrb"] or 0)
        enabled = (row["tkeep"] or 0) & (row["tstrb"] or 0)
        current = row["tdata"]
        previous = old["tdata"]
        unknown = False
        if previous is None or current is None or active & ~enabled:
            # Compare the intersection of known bits, even within one X/Z byte.
            bits = state.get(self.port.pins["tdata"], "x").rjust(self.port.width, "x")
            known = int(bits.translate(str.maketrans("01xz", "1100")), 2)
            current = int(bits.translate(str.maketrans("xz", "00")), 2)
            if previous is None:
                prior = old["_bits"]
                previous = int(prior.translate(str.maketrans("xz", "00")), 2)
                known &= int(prior.translate(str.maketrans("01xz", "1100")), 2)
            diff = (previous ^ current) & known
            unknown = any(active >> i & 1 and (known >> (8*i)) & 255 != 255
                          for i in range(self.port.width//8))
        else:
            diff = previous ^ current
        if diff:
            lanes = [i for i in range(self.port.width//8)
                     if active >> i & 1 and diff >> (8*i) & 255]
            if lanes:
                detail = f"Enabled byte lanes {lanes} changed"
                if not unknown:
                    detail += f" from {previous:#x} to {current:#x}"
                self.emit("payload", detail + ".", row)
        return unknown and old["tdata"] is not None

    def step(self, edge, time, state, reset):
        stats = self.stats
        if reset is True:
            stats["reset"] += 1
            self.clear()
            return
        stats["cycles"] += 1
        f = decode(self.port, state)
        valid, ready = f["tvalid"], f["tready"]
        row = {"edge": edge, "time": time, **f}
        if self.pending:
            for event in self.pending:
                event["window"].append(row)
            self.pending = [e for e in self.pending if edge-e["edge"] < 4]
        unknown_lane = False
        if reset is False and valid and self.held:
            unknown_lane = self.check_held(state, row)
        if reset is False and valid and f["tstrb"] is not None and f["tkeep"] is not None:
            if reserved := f["tstrb"] & ~f["tkeep"]:
                self.emit("qualifier", f"TSTRB asserted without TKEEP on lane mask {reserved:#x}.", row)
        uncertain = reset is None or valid is None or (valid and None in f.values())
        if uncertain:
            stats["unknown"] += 1
            self.emit("unknown", "Uncertain reset or active signals. Checks interrupted.", row)
            if reset is None or not valid or ready != 0:
                self.clear()
                return
            # The data is uncertain but this is still a known stalled offer.
            if f["tdata"] is None:
                f["_bits"] = state.get(self.port.pins["tdata"], "x").rjust(self.port.width, "x")
        elif unknown_lane:
            self.emit("unknown", "Previously enabled byte became unknown.", row)
            stats["unknown"] += 1
        if self.held and not valid:
            self.emit("withdrawn", "VALID dropped while a beat was pending.", row)
        cov = self.coverage
        if valid and ready:
            cov["transfer"] += 1
            cov["stall_release"] += int(bool(self.held))
            if self.history and self.history[-1]["tvalid"] and self.history[-1]["tready"]:
                cov["back_to_back"] += 1
            if "partial" in cov:
                cov["partial"] += int(f["tkeep"].bit_count() < self.port.width//8)
            if "last" in cov:
                cov["last"] += f["tlast"]
        elif valid:
            cov["stall"] += 1
            cov["multi_stall"] += int(self.run==1)
            if "stalled_last" in cov:
                cov["stalled_last"] += int(f["tlast"] == 1)
        else:
            cov["idle"] += 1
        self.held = f if valid and not ready else None
        if self.held:
            stats["stalled"] += 1
            self.run += 1
            if self.run == 1:
                self.stall_runs += 1
            if self.run > stats["longest"]:
                stats["longest"] = self.run
                self.longest_start = edge - self.run + 1
            if self.run == self.stall_limit:
                self.emit("stall", f"READY low for {self.run} consecutive valid clocks.", row)
        else:
            self.run = 0
            if not valid:
                stats["idle"] += 1
                self.ready_idle += int(ready == 1)
            else:
                stats["beats"] += 1
                self.data_bytes += (f["tkeep"] & f["tstrb"]).bit_count()
                stats["bytes"] += f["tkeep"].bit_count()
                stats["packets"] += f["tlast"]
                self.length += 1
                if self.packet_size and self.length <= self.packet_size and bool(f["tlast"]) != (self.length == self.packet_size):
                    self.emit("packet", f"Unexpected LAST={f['tlast']} at beat {self.length} of {self.packet_size}.", row)
                if f["tlast"]:
                    self.length = 0
        self.history.append(row)
        if uncertain:
            return None
        return f if valid and ready else {}

    def report(self, clock_mhz=None):
        s = self.stats
        cycles = s["cycles"]
        rate = self.data_bytes / cycles if cycles else None
        offered = s["stalled"] + s["beats"]
        perf = dict(data_bytes=self.data_bytes, data_bytes_per_cycle=rate,
                    payload_capacity_used=rate / (self.port.width // 8) if cycles else None,
                    payload_MB_s=rate * clock_mhz if cycles and clock_mhz else None,
                    ready_without_valid=self.ready_idle, stall_runs=self.stall_runs,
                    longest_stall_start=self.longest_start,
                    blocked_fraction=s["stalled"] / offered if offered else None)
        if not cycles or s["unknown"] == cycles:
            hint = "No usable samples. Check clock, reset and signal visibility."
        elif s["stalled"] > self.ready_idle:
            hint = "More blocked offers than ready gaps. Inspect downstream capacity."
        elif self.ready_idle > s["stalled"]:
            hint = "More ready gaps than blocked offers. Check source pacing and expected idle time."
        elif s["stalled"]:
            hint = "Blocked offers and ready gaps are equally frequent. Inspect both ends."
        else:
            hint = "No blocked offers or ready gaps observed."
        perf["hint"] = hint
        return dict(name=self.port.name, width=self.port.width, stats=self.stats, performance=perf,
                    counts=dict(self.totals), coverage=self.coverage, events=self.events, pending=bool(self.held))


def analyze(path, *, clock=None, reset_n=None, reset_high=None, no_reset=False,
            interfaces=(), limit=100, stall_limit=0, packet_size=0, track=(), depth=4096, mapping=None, transforms=(), writer=None,
            clock_mhz=None, pressure=(), wave_start=None, on_finding=None, vhdl_states=False):
    if clock_mhz is not None and (clock_mhz <= 0 or not isfinite(clock_mhz * 8192)):
        raise ValueError("Provide a positive clock frequency in MHz within numeric range")
    if min(limit, stall_limit, packet_size) < 0:
        raise ValueError("Thresholds must be nonnegative")
    with waveform(path) as v:
        v.vhdl_states = vhdl_states
        clk = v.signal(clock, ("clk","aclk","clock","axis_aclk","s_axis_aclk","m_axis_aclk",
                               "ap_clk","axis_clk","ui_clk"))
        rst = None if no_reset else v.signal(reset_n or reset_high,
                    ("reset_n","rst_n","aresetn","resetn","rstn","reset","rst","s_axis_aresetn",
                     "m_axis_aresetn","axis_aresetn","axis_rst_n","ap_rst_n","ap_rst"), True)
        aliases = [n for n,c in v.names.items() if c == rst]
        active = bool(reset_high)
        if not (reset_high or reset_n) and aliases:
            polarity = {n.split(".")[-1].lower() in ("reset","rst","ap_rst") for n in aliases}
            if len(polarity)>1:
                raise ValueError("Specify reset polarity explicitly")
            active = polarity.pop()
        discovered = v.ports(interfaces) if mapping is None else v.mapped_ports(mapping)
        ports = {p.name:p for p in discovered}
        if not ports or set(interfaces)-ports.keys():
            raise ValueError("No matching stream. Use list to inspect discovered interfaces.")
        selected = [p for n,p in ports.items() if not interfaces or n in interfaces]
        if packet_size and any("tlast" not in p.pins for p in selected):
            raise ValueError("Packet size requires TLAST")
        # Compare pin identities, not coincident values. Prefer short top-level paths.
        canonical = {}
        port_aliases = {}
        for port in sorted(selected, key=lambda p: (p.name.count("."), len(p.name), p.name)):
            signature = tuple(sorted(port.pins.items()))
            primary = canonical.setdefault(signature, port.name)
            if primary != port.name:
                port_aliases[port.name] = primary
        if writer:
            writer.db.executemany("INSERT INTO aliases VALUES(?,?)", port_aliases.items())
        for path_spec in (*track, *transforms):
            src, dst = path_spec[:2]
            if port_aliases.get(src, src) == port_aliases.get(dst, dst) and src != dst:
                raise ValueError(f"{src} and {dst} are aliases of the same stream")
        monitors = [Monitor(p,limit,stall_limit,packet_size,on_finding,writer) for p in selected]
        from .pressure import Pressure
        trace = Pressure(pressure, monitors, limit) if pressure else None
        trackers = []
        for src, dst in track:
            from .path import Tracker, ByteTracker
            by_name = {p.name:p for p in selected}
            if src not in by_name or dst not in by_name:
                raise ValueError("Both path endpoints must be selected")
            if by_name[src].width != by_name[dst].width:
                if ("tlast" in by_name[src].pins) != ("tlast" in by_name[dst].pins):
                    raise ValueError("Byte comparison requires TLAST on both sides or neither")
                trackers.append(ByteTracker(src,dst,depth))
            else:
                trackers.append(Tracker(src,dst,depth))
        for src,dst,rule in transforms:
            from .transform import TransformTracker
            endpoints = {p.name for p in selected if "tlast" in p.pins}
            if not {src,dst} <= endpoints:
                raise ValueError("Select two packet interfaces with TLAST")
            trackers.append(TransformTracker(src,dst,depth,rule))
        wanted = {code for p in selected for code in p.pins.values()} | {rst}
        edges = 0
        reset_schedule = sha256()
        previous_reset = False
        observations = {}
        window = None
        if wave_start is not None:
            if type(wave_start) is not int or wave_start < 1:
                raise ValueError("Choose a positive starting edge")
            pins = [(p.name, role, code) for p in selected for role, code in p.pins.items()]
            # Bound exported signal history independently of capture length.
            cost = sum(v.widths[code]+8 for _, _, code in pins)
            capacity = max(1, min(2048, 4_000_000 // cost))
            window = dict(start=wave_start, signals=[(n,k) for n,k,_ in pins], rows=[])

        for edges,(time,state) in enumerate(v.edges(clk,wanted),1):
            bit = state.get(rst,"x")
            reset = False if rst is None else None if bit in "xz" else int(bit)==active
            if reset is not previous_reset:
                reset_schedule.update(f"{edges}:{reset};".encode("ascii"))
                previous_reset = reset
            if window and wave_start <= edges < wave_start + capacity:
                window["rows"].append([time, reset, *(state.get(code, "x") for _,_,code in pins)])
            for m in monitors:
                wait = m.run
                fields = m.step(edges,time,state,reset)
                if writer:
                    writer.sample(m,edges,time,wait,fields,reset)
                if trackers:
                    observations[m.port.name] = fields
            if trace:
                trace.step(edges)
            for tracker in trackers:
                tracker.step(edges,reset,observations[tracker.source],observations[tracker.sink])
        if not edges:
            raise ValueError("No known rising edges")
        clock_name = clock or next(n for n,c in v.names.items() if c==clk)
        if writer:
            writer.db.executemany("INSERT INTO interfaces VALUES(?,?,?)",
                                  [(m.port.name, m.port.width, int(bool(m.held or ("tlast" in m.port.pins and m.length)))) for m in monitors])
            writer.db.execute("INSERT INTO capture VALUES(?,?,?)",(v.scale,clock_name,edges))
        paths = [t.report() for t in trackers]
        for path in paths:
            problem = path["first_problem"]
            if problem:
                problem["hint"] = explain(problem)
        if window and not window["rows"]:
            raise ValueError(f"Capture ends at edge {edges}")
        streams = []
        incidents = {}
        for m in monitors:
            stream = m.report(clock_mhz)
            if m.port.name in port_aliases:
                stream["alias_of"] = port_aliases[m.port.name]
            stream["selection"] = "selected" if interfaces else "mapped" if mapping is not None else "inferred"
            stream["activity"] = "transfers" if m.stats["beats"] else "no transfers"
            for event in stream["events"]:
                # Group coincident observations for navigation only. Preserve every check.
                key = (event["edge"], event["kind"], event["detail"])
                group = incidents.setdefault(key, dict(id=len(incidents), interfaces=[]))
                group["interfaces"].append(m.port.name)
                event["incident"] = group["id"]
            stream["signals"] = {key:v.widths[code] for key,code in m.port.pins.items()}
            stream["reset_schedule"] = reset_schedule.hexdigest() if rst else None
            stream["open_packet"] = bool("tlast" in m.port.pins and m.length)
            incomplete = stream["pending"] or stream["open_packet"] or not m.stats["beats"]
            stream["verdict"] = classify(stream["counts"], incomplete)
            streams.append(stream)
        failed = any(s["verdict"] == "FAIL" for s in streams)
        incomplete = any(s["verdict"] == "INCONCLUSIVE" for s in streams)
        for tracker, link in zip(trackers, paths):
            issue = link["first_problem"]
            if issue and not tracker.interrupted:
                failed = True
            incomplete |= bool(issue or link["pending"] or link.get("incomplete_input"))
        notes = []
        if any(not s["stats"]["beats"] for s in streams):
            notes.append("No transfers on one or more interfaces. Check stimulus, reset and clock.")
        if not interfaces and mapping is None:
            notes.append("Interfaces inferred by name. Verify internal signals or select specific interfaces.")
        if v.converted_values:
            notes.append("Extended VHDL logic values were treated as unknown.")
        if not paths:
            notes.append("Protocol checks cannot verify expected data. Compare with a known-good capture using streamscope diff.")
        return dict(scale=v.scale, edges=edges, clock=clock_name, verdict=verdict(failed, incomplete),
                    notes=notes, incidents=list(incidents.values()),
                    reset=aliases, active_high=active, paths=paths, window=window, pressure=trace.report() if trace else None, clock_mhz=clock_mhz, streams=streams)
