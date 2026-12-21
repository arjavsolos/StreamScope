import tempfile
import unittest
from pathlib import Path

from streamscope.analyze import analyze
from streamscope.examples import write_vcd


class Window(unittest.TestCase):
    def test_raw_masked_data_and_late_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"sample.vcd"
            write_vcd(path, ((1,1,1,0,1,0x12340000+i) for i in range(2050)))
            default = analyze(path)
            initial = analyze(path, wave_start=1)
            late = analyze(path, wave_start=2049)
            self.assertEqual(initial["streams"], default["streams"])
            self.assertEqual(late["streams"], default["streams"])
            self.assertEqual(len(initial["window"]["rows"]),2048)
            window = late["window"]
            self.assertEqual(len(window["rows"]),2)
            column = window["signals"].index(("top.m_axis","tdata"))+2
            self.assertEqual(int(window["rows"][0][column],2),0x12340800)
            self.assertEqual(window["rows"][0][0],20485)
            for edge in (0,2051):
                with self.assertRaises(ValueError):
                    analyze(path,wave_start=edge)
