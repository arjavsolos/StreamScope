import random
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
import io

from streamscope.axi4 import inspect
from streamscope.__main__ import main


class MemoryBus(unittest.TestCase):
    def trace(self,*rows):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)/"bus.vcd"
        widths = dict(wdata=32,rdata=32,wstrb=4,wlast=1,rlast=1,bresp=2,rresp=2)
        for ch in ("aw","ar","w","r","b"):
            widths[ch+"valid"] = widths[ch+"ready"] = 1
            if ch!="w":
                widths[ch+"id"] = 4
            if ch.startswith("a"):
                for key,width in dict(addr=32,len=8,burst=2,size=3).items():
                    widths[ch+key] = width
        with path.open("w") as f:
            print("$scope module tb $end $var wire 1 ! aclk $end $var wire 1 @ aresetn $end",file=f)
            for k,n in widths.items():
                print(f"$var wire {n} {k} m_axi_{k} $end",file=f)
            print("$upscope $end $enddefinitions $end",file=f)
            for i,row in enumerate(rows):
                print(f"#{10*i} 0! {row.get('rst_n',1)}@",file=f)
                for k in widths:
                    default = 2 if k.endswith("size") else int(k.endswith(("ready","burst")))
                    print(f"b{row.get(k,default):b} {k}",file=f)
                print(f"#{10*i+5} 1!",file=f)
        return path

    def test_random_partial_writes_against_word_model(self):
        rng = random.Random(1703)
        words, known, rows, expected = {}, {}, [], []
        checked = 0
        for _ in range(256):
            addr = 4 * rng.randrange(32)
            data, strobe = rng.getrandbits(32), rng.randrange(16)
            mask = sum(255 << (8*i) for i in range(4) if strobe & (1 << i))
            words[addr] = (words.get(addr, 0) & ~mask) | (data & mask)
            known[addr] = known.get(addr, 0) | mask
            checked += known[addr].bit_count() // 8
            bit = rng.randrange(32)
            observed = words[addr] ^ (1 << bit)
            rows.extend([dict(awvalid=1, awaddr=addr, wvalid=1, wlast=1,
                              wdata=data, wstrb=strobe),
                         dict(bvalid=1), dict(arvalid=1, araddr=addr),
                         dict(rvalid=1, rlast=1, rdata=observed)])
            if known[addr] & (1 << bit):
                lane = bit // 8
                expected.append((len(rows), addr+lane, words[addr].to_bytes(4, "little")[lane],
                                 observed.to_bytes(4, "little")[lane]))
        result = inspect(self.trace(*rows), readback=True, limit=256)
        self.assertEqual(result["counts"], {"readback":len(expected)})
        self.assertEqual(result["stats"]["checked_bytes"], checked)
        self.assertEqual(result["stats"]["skipped_bytes"], 1024-checked)
        self.assertEqual([(e["edge"], e["address"], e["expected"], e["actual"])
                          for e in result["events"]], expected)


    def test_interleaving_and_repeated_ids(self):
        wave = self.trace(dict(arvalid=1,arid=1,arlen=1,araddr=8),
                          dict(arvalid=1,arid=2,araddr=16,rvalid=1,rid=1),
                          dict(arvalid=1,arid=1,araddr=24,rvalid=1,rid=2,rlast=1),
                          dict(rvalid=1,rid=1,rlast=1),dict(rvalid=1,rid=1,rlast=1))
        r = inspect(wave)
        self.assertFalse(r["counts"])
        self.assertEqual([t["address"] for t in r["transactions"]],[16,8,24])
        self.assertEqual(r["stats"]["peak_reads"],2)
        with redirect_stdout(io.StringIO()) as out:
            main(["list",str(wave)])
            self.assertIn("tb.m_axi AXI4",out.getvalue())
            self.assertEqual(main(["axi4",str(wave),"--strict","--require-drained"]),0)

    def test_data_before_address(self):
        r = inspect(self.trace(dict(wvalid=1),dict(wvalid=1,wlast=1),
            dict(awvalid=1,awid=3,awlen=1),dict(awvalid=1,awid=2,wvalid=1,wlast=1),
            dict(bvalid=1,bid=2),dict(bvalid=1,bid=3)))
        self.assertFalse(r["counts"])
        self.assertEqual([t["received"] for t in r["transactions"]],[1,2])
        self.assertEqual(r["stats"]["peak_writes"],2)

    def test_faults(self):
        wave = self.trace(dict(awvalid=1,awlen=1,awaddr=4092,wvalid=1,wlast=1),
                          dict(bvalid=1,bid=3,arvalid=1,arburst=2,arlen=2),
                          dict(rvalid=1,rlast=1,bvalid=1,bresp=2))
        r = inspect(wave)
        self.assertEqual(r["counts"],dict(boundary_4k=1,wlast=1,unexpected_response=1,
                                          invalid_burst=1,rlast=1))
        self.assertEqual(r["stats"]["errors"],1)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["axi4",str(wave),"--strict"]),1)

    def test_reset_and_limit(self):
        address = dict(arvalid=1,araddr=4093)
        wave = self.trace(address,address,dict(rst_n=0),dict(rvalid=1,rlast=1))
        self.assertEqual(inspect(wave)["counts"],{"unexpected_response":1})
        with self.assertRaises(ValueError):
            inspect(wave,depth=1)

    def test_hold_and_truncation(self):
        wave = self.trace(dict(awvalid=1,awready=0,awid=2),
                          dict(awvalid=1,awid=3,wvalid=1,wlast=1),
                          dict(bvalid=1,bid=3,bready=0),dict())
        self.assertEqual(inspect(wave)["counts"],{"changed":1,"withdrawn":1})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["axi4",str(wave),"--require-drained"]),1)

    def test_legal_wrap_and_boundary(self):
        wave = self.trace(dict(arvalid=1,araddr=4092,arburst=2,arlen=3),
                          dict(rvalid=1),dict(rvalid=1),dict(rvalid=1),dict(rvalid=1,rlast=1),
                          dict(arvalid=1,araddr=4088,arlen=1),dict(rvalid=1),dict(rvalid=1,rlast=1))
        self.assertFalse(inspect(wave)["counts"])

    def test_partial_write_and_strobes(self):
        def write(data,mask):
            return dict(awvalid=1,wvalid=1,wdata=data,wstrb=mask,wlast=1)
        ack = dict(bvalid=1)
        wave = self.trace(write(0x11223344,15),ack,write(0xab00,2),ack,
                          dict(arvalid=1),dict(rvalid=1,rdata=0x1122ab44,rlast=1))
        r = inspect(wave,readback=True)
        self.assertFalse(r["counts"])
        self.assertEqual(r["stats"]["checked_bytes"],4)
        for strobe in (2,3):
            wave = self.trace(dict(write(0,strobe),awaddr=1,awsize=1),ack)
            self.assertEqual(inspect(wave)["counts"],{} if strobe==2 else {"wstrb":1})

    def test_wrap_addresses(self):
        from streamscope.axi4 import beat_span
        for burst,base,expected in [(0,3,[3]*4),(1,3,[3,4,8,12]),(2,12,[12,0,4,8])]:
            tx = dict(address=base,bytes_per_beat=4,beats=4,burst=burst)
            self.assertEqual([beat_span(dict(tx,received=i))[0] for i in range(4)],expected)

    def test_skip_ambiguous_writes(self):
        w = dict(awvalid=1,wvalid=1,wlast=1,wstrb=15)
        wave = self.trace(w,dict(w,awid=1),dict(bvalid=1,bid=1),dict(bvalid=1),
                          dict(arvalid=1),dict(rvalid=1,rlast=1,rdata=1))
        r = inspect(wave,readback=True)
        self.assertFalse(r["counts"])
        self.assertEqual(r["stats"]["skipped_bytes"],4)

    def test_memory_workspace(self):
        from streamscope.app import inspect_wave
        import json
        wave = self.trace(dict(awvalid=1,wvalid=1,wstrb=15,wlast=1,wdata=1),
                          dict(bvalid=1),dict(arvalid=1),dict(rvalid=1,rlast=1))
        result = inspect_wave(wave.parent,wave,dict(memory=True,readback=True))
        self.assertEqual((result["total"],result["findings"]),(2,1))
        page = result["reports"]["Memory"]
        data = json.loads(page.split("const data=",1)[1].split(";\n",1)[0])
        self.assertEqual(data["events"][0]["kind"],"readback")
        self.assertEqual(data["stats"]["checked_bytes"],4)

    def test_changed_field_evidence(self):
        wave = self.trace(dict(awvalid=1,awready=0,awid=1),
                          dict(awvalid=1,awid=2,awaddr=4))
        self.assertEqual(inspect(wave)["events"][0]["changes"],{"awid":[1,2],"awaddr":[0,4]})

    def test_stalled_payload_and_masking(self):
        for ch in ("r", "w"):
            def offer(data, ready):
                return {ch+"data":data, ch+"valid":1, ch+"last":1,
                        ch+"ready":ready, "wstrb":2}
            address = {"a"+ch+"valid":1, "a"+ch+"addr":1, "a"+ch+"size":0}
            for data, changed in ((0x1ff, False), (0x200, True)):
                wave = self.trace(address, offer(0x100, 0), offer(data, 1), dict(bvalid=int(ch=="w")))
                for readback in (False, True):
                    result = inspect(wave, readback=readback)
                    self.assertEqual(result["counts"], {"changed":1} if changed else {})
                    if changed:
                        self.assertEqual(result["events"][0]["changes"], {ch+"data":[256,512]})

    def test_unknown_held_data(self):
        wave = self.trace(dict(arvalid=1), dict(rvalid=1, rready=0, rlast=1))
        wave.write_text(wave.read_text().replace("b0 rdata", "bx rdata"))
        self.assertEqual(inspect(wave)["counts"], {"unknown":1})

    def test_readback_limit(self):
        write = dict(awvalid=1, wvalid=1, wstrb=15, wlast=1)
        wave = self.trace(write, dict(bvalid=1), write, dict(bvalid=1), dict(write, awaddr=4))
        with self.assertRaisesRegex(ValueError, "Incomplete readback at edge 5"):
            inspect(wave, readback=True, max_bytes=4)
        result = inspect(wave, readback=True, max_bytes=8)
        self.assertEqual(result["outstanding"], [{"channel":"aw","address_edge":5}])

    def test_hard_link_output(self):
        from contextlib import redirect_stderr
        wave = self.trace(dict(arvalid=1))
        original = wave.read_bytes()
        alias = wave.with_suffix(".json")
        alias.hardlink_to(wave)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["axi4", str(wave), "--json", str(alias)])
        self.assertEqual(wave.read_bytes(), original)

    def test_empty_bus(self):
        with self.assertRaisesRegex(ValueError,"rising edges"):
            inspect(self.trace())
