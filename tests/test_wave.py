import io
import unittest
from streamscope.vcd import VCD

HEADER = """$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 1 " reset_n $end
$var wire 1 a m_axis_tvalid $end
$var wire 1 b m_axis_tready $end
$var wire 16 c m_axis_tdata [15:0] $end
$var wire 2 d m_axis_tkeep $end
$var wire 1 e m_axis_tlast $end
$upscope $end
$enddefinitions $end
"""
START = '#0 $dumpvars 0! 1" 1a 0b b1 c b01 d 0e $end '


class Parser(unittest.TestCase):
    def test_clock(self):
        v = VCD(io.StringIO(HEADER + START + '#5 b11 c 1! #6 0! #10 1!'))
        self.assertEqual(v.scale, "1ns")
        self.assertEqual(next(v.ports()).name, "top.m_axis")
        self.assertEqual([(t,int(s["c"],2)) for t,s in v.edges("!", {"c"})], [(5,1),(10,3)])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            VCD(io.StringIO(HEADER[:-8]))
        with self.assertRaises(ValueError):
            list(VCD(io.StringIO(HEADER+"#10 #9")).edges("!",set()))

    def test_x_alias(self):
        header = HEADER.replace("$upscope", "$var wire 1 ! aclk $end $upscope")
        v = VCD(io.StringIO(header + START + " bx c #3 1!"))
        self.assertEqual(v.signal(None, ["clk","aclk"]), "!")
        self.assertEqual(next(v.edges("!", {"c"}))[1]["c"], "x"*16)
