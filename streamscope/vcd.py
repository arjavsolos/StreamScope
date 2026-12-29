"""Stream digital VCD changes in timestamp groups, preserving four-state bits."""
import re
from functools import lru_cache
from itertools import chain
from dataclasses import dataclass

_VHDL_BITS = str.maketrans("uwhl-", "xxxxx")
_VALID_BITS = re.compile("[01xz]+").fullmatch


def token_blocks(stream):
    """Split by whitespace without materializing arbitrarily long VCD lines."""
    if not hasattr(stream, "read"):
        yield from map(str.split, stream)
        return
    partial = []
    while chunk := stream.read(65536):
        words = chunk.split()
        if partial:
            if not chunk[0].isspace():
                if len(words) == 1 and not chunk[-1].isspace():
                    partial.append(chunk)
                    continue
                partial.append(words[0])
                words[0] = "".join(partial)
            else:
                yield ("".join(partial),)
            partial.clear()
        if not chunk[-1].isspace():
            partial.append(words.pop())
        yield words
    if partial:
        yield ("".join(partial),)


@dataclass
class Port:
    name: str
    pins: dict
    width: int


class VCD:
    vhdl_states = False
    converted_values = False

    def digital_bits(self, bits):
        # Preserve uncertainty, including weak levels and don't-care values.
        if self.vhdl_states and not _VALID_BITS(bits):
            converted = bits.translate(_VHDL_BITS)
            if converted != bits:
                self.converted_values = True
            return converted
        return bits

    def __init__(self, file):
        self.tokens = chain.from_iterable(token_blocks(file))
        self.scale = "ticks"
        self.names = {}
        self.widths = {}
        self.nondigital = {}
        scopes = []
        for cmd in self.tokens:
            if not cmd.startswith("$"):
                raise ValueError("Expected a VCD header")
            args = []
            for token in self.tokens:
                if token == "$end":
                    break
                args.append(token)
            else:
                raise ValueError("Truncated VCD declaration")
            if cmd == "$scope" and len(args) == 2:
                scopes.append(args[1])
            elif cmd == "$upscope" and scopes:
                scopes.pop()
            elif cmd == "$var" and len(args) >= 4:
                kind, width, code, ref = args[:4]
                width = int(width)
                if kind in ("real", "realtime", "string"):
                    encoding = "s" if kind == "string" else "r"
                    if code in self.widths or self.nondigital.setdefault(code, encoding) != encoding:
                        raise ValueError("Conflicting VCD identifier types")
                    continue
                if code in self.nondigital:
                    raise ValueError("Conflicting VCD identifier types")
                if not 1 <= width <= 65536 or self.widths.setdefault(code, width) != width:
                    raise ValueError("Unsupported signal width")
                name = ".".join(scopes + [re.sub(r"\[\d+:\d+\]$", "", ref)])
                if len(args) > 4 and ":" not in args[4]:
                    name += args[4]
                if self.names.setdefault(name, code) != code:
                    raise ValueError(f"Ambiguous declaration {name}")
            elif cmd == "$timescale":
                self.scale = "".join(args)
            elif cmd == "$enddefinitions" and not scopes:
                return
            elif cmd not in ("$comment", "$version", "$date"):
                raise ValueError(f"Unsupported VCD declaration {cmd}")
        raise ValueError("Missing $enddefinitions")

    def ports(self, selected=()):
        groups = {}
        for name, code in self.names.items():
            scope, _, signal = name.rpartition(".")
            match = re.fullmatch(r"(.*?)(tvalid|tready|tdata|tkeep|tlast|tuser|tid|tdest|tstrb)",
                                 signal, re.I)
            if match:
                prefix, role = match.groups()
                label = ".".join(filter(None, (scope, prefix.rstrip("_")))) or "stream"
                if selected and label not in selected:
                    continue
                pins = groups.setdefault(label, {})
                if pins.setdefault(role.lower(), code) != code:
                    raise ValueError(f"Ambiguous signal for {label}")
        yield from self._validate(groups)

    def mapped_ports(self, mapping):
        """Resolve only user-specified pins when auto-discovery is inappropriate."""
        if not isinstance(mapping,dict) or not mapping:
            raise ValueError("Mapping must be a nonempty object of interfaces")
        groups = {}
        allowed = {"tvalid","tready","tdata","tkeep","tlast","tuser","tid","tdest","tstrb"}
        for label,pins in mapping.items():
            if (not isinstance(label,str) or not label or not isinstance(pins,dict)
                    or not {"tvalid","tready","tdata"} <= pins.keys() <= allowed):
                raise ValueError(f"Invalid pin map for {label}")
            groups[label] = {}
            for role,path in pins.items():
                if not isinstance(path,str) or path not in self.names:
                    raise ValueError(f"Unknown signal for {label}.{role}")
                groups[label][role] = self.names[path]
        yield from self._validate(groups)

    def _validate(self,groups):
        for label, pins in groups.items():
            if not {"tvalid", "tready", "tdata"} <= pins.keys():
                continue
            width = self.widths[pins["tdata"]]
            if width % 8:
                raise ValueError(f"{label} needs byte-aligned TDATA")
            for key in ("tvalid", "tready", "tlast", "tkeep", "tstrb"):
                if key in pins and self.widths[pins[key]] != (width//8 if key in ("tkeep","tstrb") else 1):
                    raise ValueError(f"Invalid {key} width on {label}")
            yield Port(label, pins, width)

    def signal(self, explicit, candidates, optional=False):
        if explicit:
            matches = [self.names[explicit]] if explicit in self.names else []
        else:
            matches = {code for name, code in self.names.items()
                       if name.split(".")[-1].lower() in candidates}
            if optional and not matches:
                return None
        if len(matches) != 1 or self.widths[next(iter(matches))] != 1:
            names = [name for name, code in self.names.items()
                     if self.widths.get(code) == 1 and
                     name.split(".")[-1].lower() in candidates]
            hint = ", ".join(names[:8]) or "none recognized"
            raise ValueError(f"Specify one scalar {explicit or candidates[0]} by full path. Candidates: {hint}")
        return next(iter(matches))

    def changes(self, wanted, clock=None):
        # A bounded, capture-local cache avoids rescanning repeated wide
        # background values. Always check each declaration and width first.
        @lru_cache(maxsize=8)
        def valid_background(vector):
            return _VALID_BITS(self.digital_bits(vector[1:].lower())) is not None

        now, delta = 0, {}
        dumping = False
        for token in self.tokens:
            first = token[0]
            if first in "01" and len(token) == 2:
                code = token[1]
                if code not in self.widths:
                    raise ValueError(f"Undeclared identifier {code} at tick {now}")
                if code in wanted:
                    width = self.widths[code]
                    if code == clock and code in delta and delta[code] != first:
                        raise ValueError(f"Conflicting clock values at tick {now}")
                    delta[code] = first if width == 1 else first.zfill(width)
                continue
            if first == "#":
                digits = token[1:]
                if dumping or not digits.isascii() or not digits.isdigit():
                    raise ValueError(f"Invalid timestamp or unfinished dump at tick {now}")
                stamp = int(digits)
                if stamp < now:
                    raise ValueError("VCD timestamps went backwards")
                if stamp != now:
                    if delta:
                        yield now, delta
                    now, delta = stamp, {}
            elif token == "$comment":
                for part in self.tokens:
                    if part == "$end":
                        break
                else:
                    raise ValueError("Truncated comment")
            elif token == "$end":
                if not dumping:
                    raise ValueError("Unexpected end of VCD dump")
                dumping = False
            elif token in ("$dumpvars", "$dumpall", "$dumpon", "$dumpoff"):
                if dumping:
                    raise ValueError("Nested VCD dump")
                dumping = True
            else:
                kind = token[0].lower()
                if kind in "brs":
                    code = next(self.tokens, None)
                    if not code:
                        raise ValueError("Missing VCD identifier")
                    if kind != "b":
                        if self.nondigital.get(code) != kind:
                            raise ValueError(f"Invalid {kind} identifier at tick {now}")
                        continue
                    if code not in wanted:
                        width = self.widths.get(code)
                        if width is None:
                            raise ValueError(f"Undeclared identifier {code[:40]} at tick {now}")
                        if len(token)-1 > width or not valid_background(token):
                            raise ValueError(f"Bad value for {code}")
                        continue
                    bits = self.digital_bits(token[1:].lower())
                elif kind in "01xz" or (self.vhdl_states and kind in "uwhl-"):
                    code, bits = token[1:], self.digital_bits(kind)
                else:
                    raise ValueError(f"Bad VCD token {token[:40]}")
                width = self.widths.get(code)
                if width is None:
                    raise ValueError(f"Undeclared identifier {code[:40]} at tick {now}")
                if len(bits)>width or not _VALID_BITS(bits):
                    raise ValueError(f"Bad value for {code}")
                if code in wanted:
                    if code == clock and code in delta and delta[code] != bits:
                        raise ValueError(f"Conflicting clock values at tick {now}")
                    delta[code] = bits.rjust(width, bits[0] if bits[0] in "xz" else "0")
        if dumping:
            raise ValueError("Unfinished VCD dump")
        if delta:
            yield now, delta

    def edges(self, clock, wanted):
        state = {}
        for stamp, delta in self.changes(wanted | {clock}, clock):
            if delta.get(clock) in ("x", "z") and state.get(clock) in ("0", "1"):
                raise ValueError(f"Clock became unknown at tick {stamp}. Incomplete capture.")
            if state.get(clock) == "0" and delta.get(clock) == "1":
                # Same-time nonblocking assignments describe the NEXT cycle.
                yield stamp, state
            state.update(delta)
