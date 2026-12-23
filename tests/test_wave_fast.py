import io
import unittest

from streamscope.analyze import decode
from streamscope.examples import HEADER
from streamscope.vcd import VCD


class FastPaths(unittest.TestCase):
    def test_mixed_tokens(self):
        v = VCD(io.StringIO(HEADER+"#1 1c #2 bXZ c #3 b101 d 0c"))
        self.assertEqual(list(v.changes({"c"})), [
            (1, {"c":"0"*31+"1"}), (2, {"c":"x"*31+"z"}), (3, {"c":"0"*32})])

    def test_bad_selected_vector(self):
        for bits in ("10_01", "", "1"*33, "2"):
            with self.assertRaises(ValueError):
                list(VCD(io.StringIO(HEADER+"b"+bits+" c")).changes({"c"}))

    def test_masked_unknowns(self):
        port = next(VCD(io.StringIO(HEADER)).ports())
        for unknown in "xz":
            state = {"c":unknown*24+"10101010","d":"1111"}
            self.assertIsNone(decode(port,state)["tdata"])
            state["d"] = "0001"
            self.assertEqual(decode(port,state)["tdata"],170)

    def test_background_cache_checks_each_width_and_code(self):
        for value in ("b1111 a", "b1111 missing", "b11x? d"):
            v = VCD(io.StringIO(HEADER + "#1 b1111 d #2 " + value))
            with self.assertRaises(ValueError):
                list(v.changes({"c"}))
