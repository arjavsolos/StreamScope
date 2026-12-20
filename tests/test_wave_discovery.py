import unittest
from streamscope.discovery import suggest
from streamscope.vcd import VCD


class Discovery(unittest.TestCase):
    def wave(self, *names):
        wave = VCD(["$enddefinitions $end"])
        wave.names = {name: name for name in names}
        wave.widths = {name: 32 if name.endswith("data") else 1 for name in names}
        return wave

    def test_alias_and_direction(self):
        wave = self.wave("a.i_valid", "a.o_ready", "a.i_data", "a.i_ready")
        for role in ("valid", "ready", "data"):
            wave.names["b."+role] = "a."+("o_" if role == "ready" else "i_")+role
        self.assertEqual(suggest(wave), {"a.i": dict(tvalid="a.i_valid",
                         tready="a.o_ready", tdata="a.i_data")})

    def test_reject_ambiguous_incomplete_or_invalid(self):
        wave = self.wave("rx_valid", "rx_ready", "rx_data", "other.valid",
                         "tx_valid", "tx_data", "third.ready")
        self.assertEqual(list(suggest(wave)), ["rx"])
        wave.widths["rx_ready"] = 2
        self.assertFalse(suggest(wave))
        wave.widths["rx_ready"] = 1
        wave.names["rx_VALID"] = "tx_valid"
        self.assertFalse(suggest(wave))
