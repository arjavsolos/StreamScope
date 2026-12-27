"""Independent, deterministic transaction sequences through the VCD reader."""
import random
import tempfile
import unittest
from pathlib import Path

from streamscope.analyze import analyze


SOURCE, SINK = "top.s_axis", "top.m_axis"


def waveform(width, words, output, rng):
    rows = ["$timescale 1 ns $end", "$scope module top $end", "$var wire 1 ! clk $end"]
    for name, pins in (("s_axis", "abc"), ("m_axis", "def")):
        for pin, suffix, bits in zip(pins, ("valid", "ready", "data"), (1, 1, width)):
            rows.append(f"$var wire {bits} {pin} {name}_t{suffix} $end")
    rows.extend(["$upscope $end", "$enddefinitions $end"])
    accepted = [[], []]

    def cycle(port, data, ready):
        tick = 10 * len(samples)
        values = ["0a 1b b0 c", "0d 1e b0 f"]
        valid, ack, payload = ("abc", "def")[port]
        values[port] = f"1{valid} {ready}{ack} b{data:b} {payload}"
        samples.append(f"#{tick} 0! {values[0]} {values[1]} #{tick+5} 1!")
        if ready:
            accepted[port].append(len(samples))

    # Buffer the complete input before draining. The source and sink may
    # both stall, but each offered word must be held until accepted.
    samples = []
    for port, sequence in enumerate((words, output)):
        for word in sequence:
            for _ in range(rng.randrange(5)):
                cycle(port, word, 0)
            cycle(port, word, 1)
    return "\n".join(rows + samples) + "\n", accepted


class Scoreboard(unittest.TestCase):
    def test_ordered_transfers(self):
        with tempfile.TemporaryDirectory() as root:
            wave = Path(root) / "scoreboard.vcd"
            for width in (8, 16, 32, 64, 128, 512):
                for seed in range(5):
                    rng = random.Random(seed)
                    words = [(rng.getrandbits(width) & ~15) | i for i in range(16)]
                    pos = rng.randrange(1, len(words) - 1)
                    corrupt = words.copy()
                    corrupt[pos] ^= 1 << (width - 1)
                    swapped = words.copy()
                    swapped[pos], swapped[pos+1] = words[pos+1], words[pos]
                    cases = {
                        "clean": (words, 16),
                        "corrupt": (corrupt, pos),
                        "drop": (words[:pos] + words[pos+1:], pos),
                        "duplicate": (words[:pos] + words[pos-1:], pos),
                        "swap": (swapped, pos),
                        "missing tail": (words[:-1], 15),
                        "extra tail": (words + [words[-1]], 16),
                    }
                    for case, (output, prefix) in cases.items():
                        with self.subTest(width=width, seed=seed, case=case):
                            text, (src, dst) = waveform(width, words, output, random.Random(seed))
                            wave.write_text(text, encoding="ascii")
                            report = analyze(wave, track=[(SOURCE, SINK)])
                            link, = report["paths"]
                            self.assertEqual(link["matched"], prefix)
                            for stream in report["streams"]:
                                self.assertEqual(stream["counts"], {})
                            issue = link["first_problem"]
                            if case in ("clean", "missing tail"):
                                self.assertIsNone(issue)
                                self.assertEqual(link["pending"], len(words) - len(output))
                                delays = [b-a for a, b in zip(src, dst)]
                                self.assertEqual(link["min_latency"], min(delays))
                                self.assertEqual(link["max_latency"], max(delays))
                            elif case == "extra tail":
                                self.assertEqual(issue["reason"], "Output with no observed input")
                                self.assertEqual(issue["edge"], dst[-1])
                            else:
                                self.assertEqual(issue["reason"], "First unequal beat")
                                self.assertEqual(issue["edge"], dst[pos])
                                self.assertEqual(issue["source_edge"], src[pos])
                                self.assertEqual(issue["expected"]["tdata"], words[pos])
                                self.assertEqual(issue["actual"]["tdata"], output[pos])

    def test_capacity_is_not_corruption(self):
        with tempfile.TemporaryDirectory() as root:
            wave = Path(root) / "capacity.vcd"
            words = [1, 2, 3, 4]
            for width, inputs in ((8, words), (16, [0x0201, 0x0403])):
                with self.subTest(width=width):
                    text, _ = waveform(width, inputs, words, random.Random(4))
                    text = text.replace(f"wire {width} f", "wire 8 f")
                    wave.write_text(text, encoding="ascii")
                    short = analyze(wave, track=[(SOURCE, SINK)], depth=3)
                    self.assertEqual(short["verdict"], "INCONCLUSIVE")
                    problem = short["paths"][0]["first_problem"]
                    self.assertIn("depth exceeded", problem["reason"].lower())
                    self.assertIn("--depth", problem["hint"])
                    exact = analyze(wave, track=[(SOURCE, SINK)], depth=4)
                    self.assertEqual(exact["verdict"], "PASS")
                    self.assertEqual(exact["paths"][0]["matched"], 4)
                    # The sink violates VALID stability after tracking stopped.
                    wave.write_text(text + "#10000 0! 1d 0e #10005 1! "
                                    "#10010 0! 0d #10015 1!", encoding="ascii")
                    bad = analyze(wave, track=[(SOURCE, SINK)], depth=3)
                    self.assertEqual(bad["verdict"], "FAIL")
                    counts = {s["name"]: s["counts"] for s in bad["streams"]}
                    self.assertEqual(counts[SINK], {"withdrawn": 1})
