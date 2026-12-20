"""Streaming packet transformations for single, ordered AXI streams."""
import zlib
from .path import ByteTracker, byte_tokens


class TransformTracker(ByteTracker):
    def __init__(self, source, sink, depth, rule):
        super().__init__(source, sink, depth)
        self.rule = rule
        self.minimum = self.strip = 0
        self.prefix = b""
        self.fcs = rule in ("ethernet", "crc32")
        if rule == "ethernet":
            self.minimum = 60
        elif rule.startswith("prefix="):
            self.prefix = bytes.fromhex(rule[7:])
            if not 1 <= len(self.prefix) <= 65535:
                raise ValueError("Expected 1 to 65535 header bytes")
        elif rule.startswith(("strip=", "pad=")):
            n = int(rule.split("=")[1])
            if not 1 <= n <= 65535 or rule.count("=")!=1:
                raise ValueError("Expected 1 to 65535 bytes")
            if rule.startswith("strip="):
                self.strip = n
            else:
                self.minimum = n
        elif not self.fcs:
            raise ValueError("Expected ethernet, crc32, pad=N, prefix=HEX or strip=N")
        self.restart()

    def restart(self):
        self.length = self.crc = 0
        self.open_frame = False

    def source_tokens(self, beat):
        if not beat:
            return
        if not self.open_frame:
            self.open_frame = True
            for b in self.prefix:
                yield b, "header"
        for b, lane in byte_tokens(beat):
            if b == "TLAST":
                if self.length < self.strip:
                    raise ValueError("Input packet shorter than configured header")
                padding = bytes(max(0,self.minimum-self.length))
                for octet in padding:
                    yield octet, "padding"
                if self.fcs:
                    for octet in zlib.crc32(padding,self.crc).to_bytes(4,"little"):
                        yield octet, "FCS"
                yield b, "boundary"
                self.restart()
            elif b == "position":
                raise ValueError("Packet transformations require data bytes without AXI position bytes")
            else:
                self.length += 1
                if self.fcs:
                    self.crc = zlib.crc32(bytes([b]),self.crc)
                if self.length > self.strip:
                    yield b, "payload"

    def step(self, edge, reset, src, dst):
        if self.problem:
            return
        if reset:
            self.restart()
        try:
            super().step(edge,reset,src,dst)
        except ValueError as error:
            self.problem = dict(edge=edge,reason=str(error))
        if self.problem and "source_lane" in self.problem:
            phase = self.problem.pop("source_lane")
            self.problem["region"] = phase
            self.problem["reason"] = f"{self.rule} mismatch in {phase} at packet {self.packets+1}, byte offset {self.offset}"

    def report(self):
        return dict(super().report(),transform=self.rule,incomplete_input=self.open_frame)
