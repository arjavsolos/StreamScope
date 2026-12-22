"""Generate a standalone checker with conventional pin names."""
from .waveform import waveform


def generate(path, interface):
    with waveform(path) as v:
        choices = [p for p in v.ports() if not interface or p.name==interface]
    if len(choices)!=1:
        raise ValueError("Select one --interface from list")
    port = choices[0]
    pins = ["input logic clk", "input logic reset_n"]
    checks = ["valid_hold: assert property (@(posedge clk) disable iff (!reset_n) "
              "tvalid && !tready |=> tvalid);"]
    for name,code in sorted(port.pins.items()):
        width = v.widths[code]
        size = f"[{width-1}:0] " if width>1 or name in ("tkeep","tstrb") else ""
        pins.append(f"input logic {size}{name}")
        if name not in ("tvalid","tready","tdata"):
            checks.append(f"{name}_hold: assert property (@(posedge clk) disable iff (!reset_n) "
                          f"tvalid && !tready |=> $stable({name}));")
    if {"tkeep", "tstrb"} <= port.pins.keys():
        checks.append("qualifiers: assert property (@(posedge clk) disable iff (!reset_n) "
                      "tvalid |-> !(|(tstrb & ~tkeep)));")
    for lane in range(port.width//8):
        guard = "".join(f" && {name}[{lane}]" for name in ("tkeep","tstrb") if name in port.pins)
        checks.append(f"byte_{lane}: assert property (@(posedge clk) disable iff (!reset_n) "
                      f"tvalid && !tready{guard} |=> $stable(tdata[{8*lane} +: 8]));")
    checks.append("stall_release: cover property (@(posedge clk) disable iff (!reset_n) "
                  "tvalid && !tready |=> tvalid && tready);")
    return ("module streamscope_checker(\n    "+",\n    ".join(pins)+
            "\n);\n    "+"\n    ".join(checks)+"\nendmodule\n")
