"""One input to one output, same clock, ordered transparent beats."""
from collections import deque


class Tracker:
    def __init__(self, source, sink, depth):
        if source == sink or depth < 1:
            raise ValueError("Choose two distinct interfaces and a positive queue depth")
        self.source, self.sink, self.depth = source, sink, depth
        self.queue = deque()
        self.matches = self.total = self.peak = self.flushed = 0
        self.low = self.high = None
        self.problem = None
        self.interrupted = False

    def step(self, edge, reset, src, dst):
        if self.problem:
            return
        if reset is True:
            self.flushed += len(self.queue)
            self.queue.clear()
            return
        if reset is None or src is None or dst is None:
            self.interrupted = True
            self.problem = dict(edge=edge, reason="Unknown sample interrupted comparison")
            return
        if src:
            self.queue.append((edge,src))
        if dst:
            if not self.queue:
                self.problem = dict(edge=edge,reason="Output with no observed input",actual=dst)
                return
            start, expected = self.queue.popleft()
            if expected != dst:
                self.problem = dict(edge=edge, reason="First unequal beat", source_edge=start,
                                    expected=expected,actual=dst)
                return
            delay = edge-start
            self.low = delay if self.low is None else min(self.low,delay)
            self.high = delay if self.high is None else max(self.high,delay)
            self.matches += 1
            self.total += delay
        self.peak = max(self.peak,len(self.queue))
        if self.peak > self.depth:
            self.interrupted = True
            self.problem = dict(edge=edge,reason="Tracking depth exceeded")

    def report(self):
        return dict(source=self.source, sink=self.sink, matched=self.matches, pending=len(self.queue),
                    flushed=self.flushed, peak=self.peak, first_problem=self.problem,
                    min_latency=self.low, max_latency=self.high,
                    mean_latency=self.total/self.matches if self.matches else None)


def byte_tokens(beat):
    """Preserve position bytes and independent packet ends, including empty packets."""
    if not beat:
        return
    mask = beat["tkeep"]
    while mask:
        bit = mask & -mask
        lane = bit.bit_length()-1
        if beat["tstrb"] & bit:
            yield (beat["tdata"] >> (8*lane)) & 255, lane
        else:
            yield "position", lane
        mask ^= bit
    if beat["tlast"]:
        yield "TLAST", None


class ByteTracker(Tracker):
    """Compare one ordered logical byte stream across arbitrary beat widths."""
    source_tokens = staticmethod(byte_tokens)

    def __init__(self, source, sink, depth):
        super().__init__(source,sink,depth)
        self.packets = self.offset = 0

    def step(self, edge, reset, src, dst):
        if self.problem:
            return
        if reset is not False or src is None or dst is None:
            self.offset = 0
            return super().step(edge,reset,src,dst)
        for token,lane in self.source_tokens(src):
            self.queue.append((edge,token,lane))
        for actual,lane in byte_tokens(dst):
            if not self.queue:
                self.problem = dict(edge=edge,reason="Output without corresponding input",
                                    actual=actual,output_lane=lane)
                return
            start,expected,src_lane = self.queue[0]
            if expected != actual:
                boundary = "TLAST" in (expected,actual)
                reason = ("Packet length mismatch. Check TKEEP and TLAST propagation."
                          if boundary else "Byte mismatch. Check lane order, TSTRB and payload.")
                self.problem = dict(edge=edge,source_edge=start,reason=reason,
                                    packet=self.packets+1,byte_offset=self.offset,
                                    expected=expected,actual=actual,source_lane=src_lane,
                                    output_lane=lane,output_keep=dst["tkeep"])
                return
            self.queue.popleft()
            if actual=="TLAST":
                self.packets += 1
                self.offset = 0
                continue
            self.offset += 1
            delay = edge-start
            self.low = delay if self.low is None else min(self.low,delay)
            self.high = delay if self.high is None else max(self.high,delay)
            self.matches += 1
            self.total += delay
        self.peak = max(self.peak,len(self.queue))
        if self.peak > self.depth:
            self.interrupted = True
            self.problem = dict(edge=edge,reason="Byte tracking depth exceeded")

    def report(self):
        return dict(super().report(),unit="bytes",matched_packets=self.packets)
