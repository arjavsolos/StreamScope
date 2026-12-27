"""Share digital signal discovery and pre-edge sampling across file formats."""
import gzip
import heapq
from contextlib import contextmanager
from pathlib import Path
from .vcd import VCD


@contextmanager
def waveform(path):
    path = Path(path)
    if path.suffix.lower() == ".fst":
        yield FST(path)
    else:
        opener = gzip.open if path.suffix.lower() == ".gz" else open
        with opener(path,"rt",encoding="utf-8") as stream:
            yield VCD(stream)


def bits(value, width):
    if isinstance(value,int):
        return format(value, f"0{width}b")
    value = str(value).lower()
    if not value or len(value)>width or set(value)-set("01xz"):
        raise ValueError("Unsupported FST signal encoding")
    return value.rjust(width,value[0] if value[0] in "xz" else "0")


class FST(VCD):
    def __init__(self,path):
        try:
            from pywellen import Waveform
        except ImportError as error:
            raise ValueError("FST requires the optional reader. Run python -m pip install '.[fst]'") from error
        path = Path(path)
        # Validate the input before the native reader, which can panic on open.
        if not path.is_file():
            raise ValueError(f"Expected a readable FST file: {path}")
        with path.open("rb"):
            pass
        try:
            self.file = Waveform(str(path))
        except Exception as error:
            raise ValueError(f"Cannot open FST file {path}: {error}") from error
        scale = self.file.timescale
        self.scale = f"{scale.factor}{scale.unit}" if scale else "ticks"
        self.names,self.widths,self.variables = {},{},{}
        for var in self.file.all_vars():
            if not var.is_bit_vector:
                continue
            code = str(var.signal_id)
            name = var.full_name
            if self.names.setdefault(name,code)!=code:
                raise ValueError(f"Ambiguous FST signal {name}")
            if not 1<=var.bitwidth<=65536 or self.widths.setdefault(code,var.bitwidth)!=var.bitwidth:
                raise ValueError(f"Unsupported FST width for {name}")
            self.variables[code] = var

    def timeline(self,code):
        for stamp,value in self.variables[code].signal:
            yield stamp,code,bits(value,self.widths[code])

    def changes(self,wanted,clock=None):
        # Load only selected signals. Group simultaneous changes before sampling.
        timelines = [self.timeline(c) for c in wanted if c is not None]
        now,delta = None,{}
        try:
            for stamp,code,value in heapq.merge(*timelines,key=lambda item:item[0]):
                if stamp!=now:
                    if delta:
                        yield now,delta
                    now,delta = stamp,{}
                if code == clock and code in delta and delta[code] != value:
                    raise ValueError(f"Conflicting clock values at tick {stamp}")
                delta[code] = value
        except Exception as error:
            raise ValueError(f"FST signal read failed: {error}") from error
        if delta:
            yield now,delta
