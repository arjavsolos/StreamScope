import unittest
from streamscope.transform import TransformTracker


def word(data):
    mask = (1 << len(data))-1
    return dict(tdata=int.from_bytes(data,"little"),tkeep=mask,tstrb=mask,tlast=1)


class TransformTests(unittest.TestCase):
    def test_rules(self):
        for rule,expected in [("prefix=dead",b"\xde\xadabc"),("strip=2",b"c"),
                              ("pad=5",b"abc\0\0"),("pad=1",b"abc"),
                              ("crc32",b"abc\xc2\x41\x24\x35")]:
            with self.subTest(rule=rule):
                t = TransformTracker("s","m",128,rule)
                t.step(1,False,word(b"abc"),word(expected))
                self.assertIsNone(t.problem)
                self.assertEqual((t.matches,t.packets,len(t.queue)),(len(expected),1,0))

    def test_errors(self):
        with self.assertRaises(ValueError):
            TransformTracker("s","m",32,"pad=-1")
        t = TransformTracker("s","m",32,"strip=4")
        t.step(1,False,word(b"abc"),{})
        self.assertIn("shorter",t.problem["reason"])

    def test_reset(self):
        t = TransformTracker("s","m",32,"prefix=ab")
        t.step(1,False,dict(word(b"x"),tlast=0),{})
        self.assertTrue(t.report()["incomplete_input"])
        t.step(2,True,None,None)
        t.step(3,False,word(b"a"),word(b"\xaba"))
        self.assertIsNone(t.problem)
        self.assertFalse(t.report()["incomplete_input"])
        self.assertEqual(t.flushed,2)

    def test_bad_regions(self):
        for rule,expected,offset,region in [
                ("prefix=ab",b"\xaba",0,"header"),
                ("pad=5",b"a\0\0\0\0",0,"payload"),
                ("pad=5",b"a\0\0\0\0",2,"padding"),
                ("crc32",b"a\x43\xbe\xb7\xe8",4,"FCS")]:
            with self.subTest(region=region):
                altered = bytearray(expected)
                altered[offset] ^= 1
                t = TransformTracker("s","m",32,rule)
                t.step(1,False,word(b"a"),word(altered))
                self.assertEqual((t.problem["region"],t.problem["byte_offset"]),(region,offset))
