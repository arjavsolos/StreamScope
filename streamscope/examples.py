"""Generate deterministic fixtures with independent expected outcomes."""
import random

HEADER = """$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 1 R reset_n $end
$var wire 1 a m_axis_tvalid $end
$var wire 1 b m_axis_tready $end
$var wire 32 c m_axis_tdata [31:0] $end
$var wire 4 d m_axis_tkeep [3:0] $end
$var wire 1 e m_axis_tlast $end
$upscope $end
$enddefinitions $end
"""


def write_vcd(path, rows):
    with path.open("x", encoding="ascii") as file:
        file.write(HEADER)
        for i,(rst,v,r,last,k,data) in enumerate(rows):
            file.write(f"#{10*i} 0! {rst}R {v}a {r}b b{data:b} c b{k:b} d {last}e\n"
                       f"#{10*i+5} 1!\n")


def demo(clean=False):
    yield (0,0,0,0,0,0)
    for i,word in enumerate([10,20,20,20,30,40,40 if clean else 41,50,50],1):
        yield (1,1,int(i not in (2,3,6,8)),int(i==5 or (clean and i>=8) or i==9),
               1 if i==5 else 15,word)


def inject(trials, clean=False, seed=413):
    rng = random.Random(seed)
    for i in range(trials):
        word = rng.getrandbits(32)
        lane = 1 << (i % 4)
        bit = 1 << (8*(i%4)+rng.randrange(8))
        last = int(i == trials-1)
        yield (1,1,0,last,lane,word)
        # Altering disabled lanes is legal even when stalled.
        word ^= 0xffffffff ^ (0xff << (8*(i%4)))
        kind = -1 if clean else (i//4)%4
        yield (1,int(kind!=0),1,last ^ int(kind==1),lane if kind!=2 else 15,
               word ^ bit if kind==3 else word)


PIPELINE_STAGES = ["top.source", "top.buffer", "top.output"]


def write_pipeline_demo(path):
    """Three individually legal streams, one altered byte at the final stage."""
    with path.open("x", encoding="ascii") as file:
        file.write("$timescale 1 ns $end\n$scope module top $end\n")
        file.write("$var wire 1 ! clk $end\n$var wire 1 R reset_n $end\n")
        for i, stage in enumerate(PIPELINE_STAGES):
            name = stage.split(".")[-1]
            for key, width in (("valid", 1), ("ready", 1), ("data", 32), ("last", 1)):
                file.write(f"$var wire {width} {key}{i} {name}_t{key} $end\n")
        file.write("$upscope $end\n$enddefinitions $end\n")
        for cycle in range(16):
            file.write(f"#{cycle*10} 0! {int(cycle>0)}R\n")
            for i in range(3):
                beat = cycle - 2*i
                valid = 1 <= beat <= 8
                word = 0x12340000 + beat if valid else 0
                if i == 2 and beat == 5:
                    word ^= 0x100
                file.write(f"{int(valid)}valid{i} 1ready{i} b{word:b} data{i} {int(beat==8)}last{i}\n")
            file.write(f"#{cycle*10+5} 1!\n")
