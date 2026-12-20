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

    def step(self, edge, reset, src, dst):
        if self.problem:
            return
        if reset is True:
            self.flushed += len(self.queue)
            self.queue.clear()
            return
        if reset is None or src is None or dst is None:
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
            self.problem = dict(edge=edge,reason="Tracking depth exceeded")

    def report(self):
        return dict(source=self.source, sink=self.sink, matched=self.matches, pending=len(self.queue),
                    flushed=self.flushed, peak=self.peak, first_problem=self.problem,
                    min_latency=self.low, max_latency=self.high,
                    mean_latency=self.total/self.matches if self.matches else None)
