import random
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from streamscope.axil import inspect
from streamscope.__main__ import main


class Lite(unittest.TestCase):
    def trace(self, *rows):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)/"wave.vcd"
        widths = dict(awaddr=32,awprot=3,wdata=32,wstrb=4,bresp=2,araddr=32,rdata=32,rresp=2)
        for channel in ("aw","w","ar","b","r"):
            widths[channel+"valid"] = widths[channel+"ready"] = 1
        with path.open("w") as f:
            print("$scope module top $end $var wire 1 ! aclk $end $var wire 1 @ aresetn $end",file=f)
            for key,n in widths.items():
                print(f"$var wire {n} {key} s_axi_{key} $end",file=f)
            print("$upscope $end $enddefinitions $end",file=f)
            for i,row in enumerate(rows):
                print(f"#{10*i} 0! {row.get('reset',1)}@",file=f)
                for k in widths:
                    v = row.get(k,int(k.endswith("ready")))
                    print(f"b{v:b} {k}",file=f)
                print(f"#{10*i+5} 1!",file=f)
        return path

    def test_random_stalled_reads(self):
        rng = random.Random(1701)
        rows, expected = [], []
        for _ in range(128):
            rows.append(dict(arvalid=1, araddr=rng.randrange(64)*4))
            old = dict(rdata=rng.getrandbits(32), rresp=rng.choice([0, 2, 3]))
            rows.extend([dict(rvalid=1, rready=0, **old)] * rng.randint(1, 6))
            new = old.copy()
            changes = {}
            if rng.randrange(2):
                new["rdata"] ^= 1 << rng.randrange(32)
                changes["rdata"] = [old["rdata"], new["rdata"]]
            if rng.randrange(2):
                new["rresp"] = 0 if old["rresp"] else 2
                changes["rresp"] = [old["rresp"], new["rresp"]]
            rows.append(dict(rvalid=1, **new))
            if changes:
                expected.append((len(rows), changes))
        result = inspect(self.trace(*rows), limit=128)
        self.assertEqual(result["counts"], {"changed": len(expected)})
        self.assertEqual([(e["edge"], e["changes"]) for e in result["events"]], expected)

    def test_fifo_and_independent_channels(self):
        wave = self.trace(dict(wvalid=1,wstrb=15,wdata=17,arvalid=1,araddr=8),
                          dict(wvalid=1,wstrb=15,wdata=22,awvalid=1,awaddr=4,arvalid=1,araddr=12),
                          dict(awvalid=1,awaddr=16,rvalid=1,bvalid=1,bready=0),
                          dict(rvalid=1,bvalid=1),dict(bvalid=1))
        result = inspect(wave)
        self.assertFalse(result["counts"])
        self.assertEqual(result["stats"]["peak_reads"],2)
        self.assertEqual([(t["awaddr"],t["wdata"],t["cycles"]) for t in result["transactions"]
                          if t["channel"]=="b"],[(4,17,2),(16,22,2)])
        self.assertEqual([t["araddr"] for t in result["transactions"] if "araddr" in t],[8,12])

    def test_early_offer_and_holds(self):
        r = inspect(self.trace(dict(awvalid=1,wvalid=1,bvalid=1,bready=0),
                               dict(bvalid=1,bresp=2,arvalid=1,arready=0),
                               dict(rvalid=1)))
        self.assertEqual(r["counts"],dict(early_response=2,changed=1,withdrawn=1))
        self.assertEqual(r["stats"]["errors"],1)

    def test_reset_and_depth(self):
        r = inspect(self.trace(dict(arvalid=1),dict(reset=0),dict(rvalid=1)))
        self.assertEqual(r["counts"],{"early_response":1})
        with self.assertRaises(ValueError):
            inspect(self.trace(dict(awvalid=1),dict(awvalid=1)),depth=1)

    def test_address_first_and_ci(self):
        wave = self.trace(dict(awvalid=1),dict(wvalid=1),dict(bvalid=1,bresp=3))
        with redirect_stdout(io.StringIO()) as out:
            main(["list",str(wave)])
            self.assertIn("top.s_axi AXI4-Lite",out.getvalue())
            self.assertEqual(main(["axil",str(wave),"--strict","--require-drained"]),0)
            self.assertEqual(main(["axil",str(wave),"--fail-on-error"]),1)
            self.assertEqual(main(["axil",str(self.trace(dict(wvalid=1))),"--require-drained"]),1)

    def test_disabled_write_lanes(self):
        wave = self.trace(dict(awvalid=1,wvalid=1,wready=0,wstrb=1,wdata=0x1201),
                          dict(wvalid=1,wstrb=1,wdata=0x3401),dict(bvalid=1))
        result = inspect(wave)
        self.assertFalse(result["counts"])
        self.assertEqual(result["transactions"][0]["wdata"],1)

    def test_response_overlaps_next_request(self):
        request = dict(awvalid=1,wvalid=1,arvalid=1)
        response = dict(bvalid=1,rvalid=1)
        result = inspect(self.trace(request, {**request, **response}, response))
        self.assertEqual(result["counts"], {})
        self.assertEqual([t["cycles"] for t in result["transactions"]], [1]*4)

    def test_response_dependencies(self):
        result = inspect(self.trace(dict(awvalid=1),
                                    dict(wvalid=1,bvalid=1,bready=0,rvalid=1)))
        write, read = result["events"]
        self.assertEqual(write["reason"], "same_edge")
        self.assertEqual(write["accepted_now"], ["w"])
        self.assertEqual(read["reason"], "no_prior_request")
        self.assertEqual(read["unobserved"], ["ar"])

    def test_replay_distinguishes_data_and_response(self):
        import json
        a = self.trace(dict(arvalid=1), dict(rvalid=1,rready=0), dict(rvalid=1,rdata=1))
        b = self.trace(dict(arvalid=1), dict(rvalid=1,rready=0), dict(rvalid=1,rresp=2))
        case = a.parent/"case"
        with redirect_stdout(io.StringIO()):
            for wave in (a,b):
                main(["repro",str(wave),str(wave.parent/"case"),"--protocol","axil",
                      "--clock","top.aclk","--reset-n","top.aresetn","--interface","top.s_axi"])
            self.assertEqual(main(["replay",str(case)]),0)
            (case/"trace.vcd").write_bytes((b.parent/"case"/"trace.vcd").read_bytes())
            self.assertEqual(main(["replay",str(case)]),1)
        data = json.loads((case/"case.json").read_text())
        self.assertEqual(data["expected"]["changes"],{"rdata":[0,1]})

    def test_response_with_unknown_payload(self):
        for code in range(4):
            for bit in "xz":
                wave = self.trace(dict(arvalid=1),dict(rvalid=1,rresp=code))
                wave.write_text(wave.read_text().replace("b0 rdata",f"b{bit} rdata"))
                report = inspect(wave)
                self.assertEqual(report["stats"]["reads"],1)
                self.assertEqual(report["stats"]["errors"],int(code >= 2))
                self.assertIsNone(report["transactions"][0]["rdata"])
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(main(["axil",str(wave),"--fail-on-error"]),int(code>=2))

    def test_error_accounting_independent_of_other_channels(self):
        wave = self.trace(dict(arvalid=1),dict(rvalid=1,rresp=3,awvalid=1))
        wave.write_text(wave.read_text().replace("b0 awaddr", "bx awaddr"))
        report = inspect(wave)
        self.assertEqual(report["stats"]["errors"],1)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["axil", str(wave), "--fail-on-error"]),1)

    def test_no_edges(self):
        with self.assertRaisesRegex(ValueError, "rising edges"):
            inspect(self.trace())
