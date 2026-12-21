"""Correlate overlapping stalled offers on a user-ordered synchronous path."""


class Pressure:
    def __init__(self, names, monitors, limit):
        by_name = {m.port.name: m for m in monitors}
        if len(names) < 2 or len(set(names)) != len(names) or not set(names) <= by_name.keys():
            raise ValueError("Choose at least two distinct selected interfaces in source-to-sink order")
        self.stages = [by_name[n] for n in reversed(names)]
        self.limit = limit
        self.count = self.ties = self.source_starts = self.max_delay = 0
        self.examples = []

    def step(self, edge):
        if self.stages[-1].run != 1:
            return
        self.source_starts += 1
        if any(m.run == 0 for m in self.stages):
            return
        starts = [edge - m.run + 1 for m in self.stages]
        if any(a > b for a, b in zip(starts, starts[1:])):
            return
        self.count += 1
        delay = edge - starts[0]
        self.ties += delay == 0
        self.max_delay = max(delay, self.max_delay)
        if len(self.examples) < self.limit:
            self.examples.append(starts)

    def report(self):
        order = [m.port.name for m in self.stages]
        return dict(stages=order, source_starts=self.source_starts, matches=self.count,
                    simultaneous=self.ties, max_lag=self.max_delay if self.count else None,
                    starts=self.examples)
