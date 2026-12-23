import random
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

    def test_random_waits_and_data(self):
        rng = random.Random(1702)
        rows, expected = [], []
        for _ in range(64):
            addr, data = rng.randrange(256), rng.randrange(256)
            write, wait = rng.randrange(2), rng.randrange(9)
            expected.append((addr, write, data, wait))
            rows.append(f"1a 0b 0c {write}d b{addr:b} e b{data:b} f bx g")
            rows.extend(["1b 0c"] * wait)
            rows.append(f"1b 1c b{data:b} g")
        result = self.trace(*rows)
        self.assertFalse(result["counts"])
        self.assertEqual([(t["address"], t["write"], t["data"], t["wait"])
                          for t in result["transactions"]], expected)
        self.assertEqual(result["stats"]["waits"], sum(t[3] for t in expected))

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

    def test_drain_gate(self):
        from contextlib import redirect_stdout
        from streamscope.__main__ import main
        import io
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            path = Path(tmp)/"bus.vcd"
            path.write_text(HEADER + "#5 1!")
            self.assertEqual(main(["apb", str(path), "--require-drained"]), 1)

    def test_error_policy(self):
        import io
        import json
        from contextlib import redirect_stdout
        from streamscope.__main__ import main

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            wave = Path(tmp)/"bus.vcd"
            out = wave.with_suffix(".json")
            # PSLVERR is only meaningful on a completed access.
            for write in (0, 1):
                for error in (0, 1):
                    wave.write_text(HEADER + f"{write}d b11 g 1h #5 1! #10 0! 1b #15 1! "
                                    f"#20 0! 1c {error}h #25 1!")
                    args = ["apb",str(wave),"--json",str(out),"--limit","0"]
                    self.assertEqual(main(args+["--strict"]),0)
                    self.assertEqual(main(args+["--fail-on-error"]),error)
                    report = json.loads(out.read_text())
                    self.assertEqual(report["verdict"],"FAIL" if error else "PASS")
                    self.assertEqual(report["stats"]["slave_errors"],error)
                    self.assertEqual(report["transactions"],[])

    def test_known_error_with_unknown_request(self):
        report = self.trace("", "1b 1c 1h bx f")
        self.assertEqual(report["stats"]["slave_errors"],1)
        self.assertEqual(report["counts"],{"unknown request":1})

    def test_reset_during_wait(self):
        report = self.trace("", "1b", "", "0r 1h 1c", "1r 0b 0h", "1b")
        self.assertFalse(report["counts"])
        self.assertEqual(report["stats"]["slave_errors"],0)
        self.assertEqual(report["stats"]["longest"],2)
        self.assertEqual([tx["wait"] for tx in report["transactions"]],[0])
