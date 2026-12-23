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
