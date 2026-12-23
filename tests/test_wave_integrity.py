"""Negative tests for capture integrity, coverage and replay."""
import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from streamscope.__main__ import main
from streamscope.analyze import analyze
from streamscope.examples import write_vcd


class Integrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.wave = self.root/"trace.vcd"
        self.beat = (1,1,1,0,15,17)
        self.idle = (1,0,1,0,15,0)

    def cli(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                return main(list(map(str,args)))
            except SystemExit as exc:
                return exc.code

    def test_malformed_changes(self):
        write_vcd(self.wave, [self.beat])
        prefix = self.wave.read_text()
        for bad in ("b1111", "b1111 missing", "1missing", "b1x2 c", "b00000 d",
                    "r3.0 c", "$dumpvars 1a", "#1_0", "#+10"):
            with self.subTest(bad=bad):
                self.wave.write_text(prefix+"#10 0! 1a 0b "+bad+" #15 1! #20 0! 0a #25 1!")
                self.assertEqual(self.cli("analyze", self.wave, "--strict","--no-html"), 2)

    def test_timestamp_like_declared_identifier(self):
        write_vcd(self.wave, [self.beat])
        self.wave.write_text(self.wave.read_text().replace(" d m_axis_tkeep"," #15 m_axis_tkeep")
                             .replace("b1111 d","b1111 #15"))
        self.assertEqual(analyze(self.wave)["streams"][0]["stats"]["bytes"],4)

    def test_seeded_stall_mutations(self):
        rng = random.Random(5882)
        for index in range(128):
            data = rng.getrandbits(32)
            keep = rng.randrange(16)
            bit = rng.randrange(32)
            accepted = index % 4 != 0
            rows = [(1,1,0,0,keep,data)] * rng.randint(1,5)
            rows.append((1,int(accepted),1,0,keep,data ^ (1 << bit)))
            path = self.root/f"{index}.vcd"
            write_vcd(path,rows)
            # Independent byte oracle, using the original byte enables.
            enabled = f"{keep:04b}"[::-1][bit//8] == "1"
            expected = {"withdrawn":1} if not accepted else {"payload":1} if enabled else {}
            self.assertEqual(analyze(path)["streams"][0]["counts"],expected,index)

    def test_unfinished_packet(self):
        write_vcd(self.wave,[self.beat,self.idle,self.beat])
        out = self.root/"result.json"
        self.assertEqual(self.cli("analyze", self.wave, "--json",out,"--strict","--packet-size",3,
                                  "--require-drained","--no-html"),1)
        self.assertEqual(json.loads(out.read_text())["verdict"],"INCONCLUSIVE")

    def test_schema_and_reset(self):
        other = self.root/"other.vcd"
        write_vcd(self.wave,[self.beat,self.idle,self.beat])
        write_vcd(other,[self.beat,(0,0,0,0,0,0),self.beat])
        self.assertEqual(self.cli("diff",self.wave,other,"--strict-timing"),1)
        other.write_text(self.wave.read_text().replace("$var wire 1 e m_axis_tlast $end","")
                         .replace(" 0e",""))
        self.assertEqual(self.cli("diff",self.wave,other),1)

    def test_manifest_downgrade(self):
        case = self.root/"case"
        write_vcd(self.wave, [(1,1,0,1,15,1),(1,1,1,1,15,2)])
        self.assertEqual(self.cli("repro",self.wave,case,"--protocol","axis","--clock","top.clk",
                                  "--interface","top.m_axis","--reset-n","top.reset_n"),0)
        path = case/"case.json"
        data = json.loads(path.read_text())
        for field in ("interface","time"):
            altered = json.loads(path.read_text())
            if field == "interface":
                altered[field] = "wrong"
            else:
                altered["original"][field] += 1
            path.write_text(json.dumps(altered))
            self.assertEqual(self.cli("replay",case),1)
            path.write_text(json.dumps(data))
        data.pop("version")
        path.write_text(json.dumps(data))
        self.assertEqual(self.cli("replay",case),2)
        self.assertEqual(self.cli("replay",case,"--allow-legacy"),2)
        data.pop("manifest_sha256")
        data.pop("trace_sha256")
        path.write_text(json.dumps(data))
        self.assertEqual(self.cli("replay",case),2)
        self.assertEqual(self.cli("replay",case,"--allow-legacy"),0)

    def test_seeded_structural_corruption(self):
        rng = random.Random(442)
        write_vcd(self.wave, [self.beat] * 16)
        lines = self.wave.read_text().splitlines()
        vectors = [i for i, line in enumerate(lines) if " b1111 d " in line]
        self.assertEqual(len(vectors),16)
        for _ in range(32):
            index = rng.choice(vectors)
            broken = lines.copy()
            broken[index] = broken[index].replace(" b1111 d ", rng.choice(
                (" b1111 ", " b1111 unexpected ", " b11111 d ", " b111? d ")))
            self.wave.write_text("\n".join(broken))
            with self.assertRaises(ValueError):
                analyze(self.wave)

    def test_json_verdict_matches_strict_exit(self):
        for name, rows, expected in (
                ("clean",[(1,1,1,1,15,1)],"PASS"),
                ("partial",[self.beat],"INCONCLUSIVE"),
                ("held",[(1,1,0,1,15,1)],"INCONCLUSIVE"),
                ("withdrawn",[(1,1,0,1,15,1),self.idle],"FAIL")):
            path = self.root/(name+".vcd")
            write_vcd(path,rows)
            out = self.root/(name+".json")
            rc = self.cli("analyze",path,"--no-html","--strict","--json",out)
            self.assertEqual(rc,int(expected!="PASS"))
            self.assertEqual(json.loads(out.read_text())["verdict"],expected)
