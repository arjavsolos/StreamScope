from pathlib import Path
import tempfile
import unittest
from streamscope.apb import inspect

HEADER = """$scope module dut $end
$var wire 1 ! pclk $end
$var wire 1 r presetn $end
$var wire 1 a psel $end
$var wire 1 b penable $end
$var wire 1 c pready $end
$var wire 1 d pwrite $end
$var wire 8 e paddr $end
$var wire 8 f pwdata $end
$var wire 8 g prdata $end
$var wire 1 h pslverr $end
$upscope $end
$enddefinitions $end
#0 0! 1r 1a 0b 0c 1d b1 e b10 f bx g 0h
"""


class APB(unittest.TestCase):
    def trace(self,*rows):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"bus.vcd"
            path.write_text(HEADER+"".join(f"#{10*i+1} 0! {row} #{10*i+5} 1! " for i,row in enumerate(rows)))
            return inspect(path)

    def test_back_to_back(self):
        p = self.trace("","1b","","1c","0b 0d bx f","1b b11 g","0a")
        self.assertEqual(p["counts"],{})
        self.assertEqual([t["data"] for t in p["transactions"]],[2,3])
        self.assertEqual(p["stats"]["longest"],2)

    def test_violations(self):
        p = self.trace("1b","b11 f","0a","1a 0b","","1b 1c 1h")
        self.assertEqual(len(p["events"]),4)
        self.assertEqual(p["stats"]["slave_errors"],1)

    def test_reset_and_shared_enable(self):
        p = self.trace("","0r","1r 0a 1b","1a 0b","1b xc")
        self.assertEqual(p["counts"],{"unknown ready":1})
