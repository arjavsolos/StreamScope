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

    def test_chunk_boundaries(self):
        from itertools import chain
        from streamscope.vcd import token_blocks
        text = HEADER+"#0 0! b1010 c\t\r\n  #10 1!\n$comment "+("z"*149)+" $end"
        for width in range(1, 80):
            class ShortRead(io.StringIO):
                def read(self, size):
                    return super().read(min(size, width))
            with self.subTest(width=width):
                self.assertEqual(list(chain.from_iterable(token_blocks(ShortRead(text)))), text.split())
                self.assertEqual(list(VCD(ShortRead(text)).changes({"!"})), [(0, {"!":"0"}), (10, {"!":"1"})])

    def test_packed_capture_uses_bounded_reads(self):
        class Packed(io.StringIO):
            def __iter__(self):
                raise AssertionError("A single line could contain the entire capture")

            def read(self, size):
                if not 0 < size <= 65536:
                    raise AssertionError("Expected bounded reads")
                return super().read(size)

        raw = HEADER.replace("\n"," ") + "0a 1a " * 100000 + "#4 0a"
        self.assertEqual(list(VCD(Packed(raw)).changes({"a"})), [(0, {"a":"1"}), (4, {"a":"0"})])

    def test_masked_words_against_byte_reference(self):
        import random
        from streamscope.vcd import Port
        rng = random.Random(812)
        for lanes in (1, 4, 16, 64, 128):
            port = Port("s", {"tdata":"d", "tkeep":"k", "tstrb":"s"}, lanes*8)
            for _ in range(32):
                word = rng.getrandbits(8*lanes)
                keep, strobe = rng.getrandbits(lanes), rng.getrandbits(lanes)
                state = {"d":bin(word)[2:].zfill(lanes*8), "k":bin(keep)[2:], "s":bin(strobe)[2:]}
                expected = sum(word & (255 << (8*i)) for i in range(lanes)
                               if keep & strobe & (1 << i))
                self.assertEqual(decode(port, state)["tdata"], expected)
