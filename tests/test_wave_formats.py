import sys
import unittest
from unittest.mock import patch

from streamscope.waveform import FST, bits


class Formats(unittest.TestCase):
    def test_optional_dependency(self):
        with patch.dict(sys.modules,{"pywellen":None}):
            with self.assertRaisesRegex(ValueError,"optional reader"):
                FST("absent.fst")

    def test_vector_values(self):
        self.assertEqual(bits(0,4),"0000")
        self.assertEqual(bits("X01",5),"xxx01")
        self.assertEqual(bits("Z",2),"zz")
        self.assertEqual(bits(2**80,81),"1"+"0"*80)

    def test_simultaneous_changes(self):
        reader=FST.__new__(FST)
        changes={"clk":[(0,"clk","0"),(5,"clk","1")],
                 "data":[(0,"data","1"),(5,"data","0")]}
        reader.timeline=lambda code: iter(changes[code])
        self.assertEqual([(t,s["data"]) for t,s in reader.edges("clk",{"data",None})],[(5,"1")])
