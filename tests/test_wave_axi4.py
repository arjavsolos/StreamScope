from itertools import product
import random
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
import io

from streamscope.axi4 import inspect
from streamscope.__main__ import main


class MemoryBus(unittest.TestCase):
    def trace(self, *rows, bits=32):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)/"bus.vcd"
        widths = dict(wdata=bits,rdata=bits,wstrb=bits//8,wlast=1,rlast=1,bresp=2,rresp=2)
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
                    sample = row.get(k, default)
                    raw = sample if isinstance(sample, str) else format(sample, "b")
                    print(f"b{raw} {k}", file=f)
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


    def test_concurrent_bursts_against_schedule(self):
        # Two banks avoid read/write races. Keep four requests per ID queued
        # and identify each by its original slot, independently of the decoder.
        rng = random.Random(1706)
        slots = range(16)
        words = [[rng.getrandbits(32) for _ in range(rng.randint(2, 8))]
                 for _ in range(32)]
        rows, expected, faults = [], [], []
        addresses, last_data, committed = {}, {}, {}

        def request(ch, slot):
            addresses[ch, slot] = len(rows) + 1
            return {ch+"valid": 1, ch+"id": slot % 4, ch+"addr": slot * 32,
                    ch+"len": len(words[slot]) - 1}

        def complete(ch, slot):
            start = addresses[ch, slot]
            count = len(words[slot])
            tx = dict(channel=ch, address=slot * 32, id=slot % 4, address_edge=start,
                      beats=count, received=count, bytes_per_beat=4, burst=1,
                      errors=0, response_edge=len(rows), cycles=len(rows)-start)
            if ch == "aw":
                tx["last_data_edge"] = last_data[slot]
                committed[slot] = len(rows)
            expected.append(tx)

        # Preload bank 0, then read bank 0 while writing bank 1, then drain.
        for phase in range(3):
            writes = [16*phase + i for i in slots] if phase < 2 else []
            reads = [16*(phase-1) + i for i in slots] if phase else []
            for i in slots:
                row = request("aw", writes[i]) if writes else {}
                if reads:
                    row.update(request("ar", reads[i]))
                rows.append(row)

            for slot in writes:
                for j, word in enumerate(words[slot]):
                    rows.append(dict(wvalid=1, wdata=word, wstrb=15,
                                     wlast=int(j == len(words[slot])-1)))
                last_data[slot] = len(rows)

            # Reverse B order across IDs only. Stripe R beats across IDs,
            # finishing each group before reusing its IDs in the next group.
            responses = [slot for i in range(0, len(writes), 4)
                         for slot in reversed(writes[i:i+4])]
            beats = [(slot, j) for i in range(0, len(reads), 4)
                     for j in range(8) for slot in reads[i:i+4] if j < len(words[slot])]
            for k in range(max(len(responses), len(beats))):
                row = {}
                if k < len(responses):
                    row.update(bvalid=1, bid=responses[k] % 4)
                if k < len(beats):
                    slot, j = beats[k]
                    last = j == len(words[slot])-1
                    row.update(rvalid=1, rid=slot % 4, rdata=words[slot][j], rlast=int(last))
                stall = rng.randrange(3)
                for _ in range(stall):
                    rows.append(dict(row, bready=0, rready=0))
                rows.append(row)
                if k < len(beats):
                    if j == 1:
                        faults.append((len(rows), stall, slot, j))
                    if last:
                        complete("ar", slot)
                if k < len(responses):
                    complete("aw", responses[k])

        events = []
        for corrupt in (False, True):
            if corrupt:
                for edge, stall, slot, j in faults:
                    lane = slot % 4
                    for row in rows[edge-stall-1:edge]:
                        row["rdata"] ^= 1 << (8*lane)
                    byte = words[slot][j].to_bytes(4, "little")[lane]
                    events.append(dict(edge=edge, time=10*edge-5, channel="r", kind="readback",
                                       address=32*slot+4*j+lane, id=slot % 4, beat=j+1,
                                       expected=byte, actual=byte ^ 1,
                                       write_response_edge=committed[slot]))
            with self.subTest(corrupt=corrupt):
                wave = self.trace(*rows)
                result = inspect(wave, readback=True, depth=16, limit=64)
                self.assertEqual(result["stats"], dict(active=len(rows), reads=32, writes=32,
                                 peak_reads=16, peak_writes=16, errors=0, skipped_bytes=0,
                                 checked_bytes=4*sum(map(len, words))))
                self.assertEqual(result["transactions"], expected)
                self.assertEqual(result["events"], events)
                self.assertEqual(result["counts"], {"readback": 32} if corrupt else {})
                self.assertFalse(any(result["pending"].values()))
                self.assertFalse(result["held"])
                self.assertFalse(result["outstanding"])
                if not corrupt:
                    with self.assertRaisesRegex(ValueError, "writes depth exceeded at edge 16"):
                        inspect(wave, depth=15)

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

    def test_concurrent_partial_writes_preserve_uncontested_lanes(self):
        # Byte 1 has two writers. B order alone cannot resolve its value.
        for first in (0, 1):
            with self.subTest(first_response=first):
                wave = self.trace(
                    dict(awvalid=1, awid=0, wvalid=1, wlast=1, wstrb=3, wdata=0x2211),
                    dict(awvalid=1, awid=1, wvalid=1, wlast=1, wstrb=14, wdata=0x55443300),
                    dict(bvalid=1, bid=first),
                    dict(bvalid=1, bid=1-first),
                    dict(arvalid=1),
                    dict(rvalid=1, rlast=1, rdata=0x5545ff10),
                    dict(awvalid=1, wvalid=1, wlast=1, wstrb=2, wdata=0x6600),
                    dict(bvalid=1),
                    dict(arvalid=1),
                    dict(rvalid=1, rlast=1, rdata=0x55446711))
                result = inspect(wave, readback=True)
                self.assertEqual(result["stats"]["checked_bytes"], 7)
                self.assertEqual(result["stats"]["skipped_bytes"], 1)
                self.assertEqual(result["counts"], {"readback": 3})
                self.assertEqual(
                    [(e["edge"], e["address"], e["expected"], e["actual"],
                      e["write_response_edge"]) for e in result["events"]],
                    [(6, 0, 0x11, 0x10, 3+first), (6, 2, 0x44, 0x45, 4-first),
                     (10, 1, 0x66, 0x67, 8)])

    def test_memory_links_reused_id_and_partial_report(self):
        from streamscope.app import memory_links

        wave = self.trace(
            dict(awvalid=1, awid=7, wvalid=1, wlast=1, wstrb=15, wdata=1),
            dict(bvalid=1, bid=7),
            dict(arvalid=1, arid=3),
            dict(arvalid=1, arid=3, arlen=1),
            dict(rvalid=1, rid=3, rlast=1, rdata=1),
            dict(rvalid=1, rid=3, rdata=2),
            dict(rvalid=1, rid=3, rlast=1))
        for limit, read, write in ((3, 2, 0), (2, None, 0), (1, None, 0)):
            report = inspect(wave, readback=True, limit=limit)
            self.assertEqual(memory_links(report["transactions"], report["events"]),
                             {0: dict(read=read, write=write)})
        self.assertEqual(memory_links([], report["events"]), {0: dict(read=None, write=None)})

    def test_handshake_windows(self):
        rows = [dict(rst_n=0), dict(arvalid=1)] + [{} for _ in range(30)]
        rows += [dict(rvalid=1, rready=0, rlast=1), dict(rvalid=1, rlast=1)]
        rows += [{} for _ in range(20)]
        path = self.trace(*rows)
        plain = inspect(path)
        self.assertNotIn("wave", plain)
        report = inspect(path, capture=True)
        wave = report.pop("wave")
        self.assertEqual(report, plain)
        self.assertEqual(set(wave["samples"]), set(range(1, 9)) | set(range(28, 41)))
        self.assertNotIn("rdata", wave["signals"])
        for edge, signal, expected in ((1, "reset_n", "0"), (2, "arvalid", "1"),
                                       (33, "rready", "0"), (34, "rready", "1"),
                                       (34, "rlast", "1"), (35, "rvalid", "0")):
            self.assertEqual(wave["samples"][edge][wave["signals"].index(signal)], expected)
        self.assertEqual(inspect(path, capture=True, limit=0)["wave"]["samples"], {})

    def test_finding_windows_survive_transaction_limit(self):
        path = self.trace(dict(arvalid=1), dict(rvalid=1, rlast=1),
                          *([{}]*20), dict(rvalid=1), dict(rvalid=1))
        path.write_text(path.read_text().replace("#220 0! 1@", "#220 0! x@").replace("#230 0! 1@", "#230 0! z@"))
        result = inspect(path, capture=True, limit=1)
        self.assertEqual(result["events"][0]["edge"], 23)
        wave = result["wave"]
        self.assertEqual(wave["samples"][23][wave["signals"].index("reset_n")], "x")
        self.assertEqual(wave["samples"][24][wave["signals"].index("reset_n")], "z")
        self.assertEqual(max(wave["samples"]), 24)
        self.assertNotIn(15, wave["samples"])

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
        self.assertIn("4", data["wave"]["samples"])
        self.assertEqual(data["links"], {"0": {"read": 1, "write": 0}})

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

    def test_narrow_stalled_incr_bursts(self):
        # Explicit byte addresses on a 64-bit bus. Only the first transfer
        # starts unaligned. Later beats can roll into the next bus word.
        cases = (
            (0, ((7,), (8,), (9,), (10,))),
            (1, ((5,), (6, 7), (8, 9), (10, 11))),
            (2, ((2, 3), (4, 5, 6, 7), (8, 9, 10, 11))),
            (2, ((7,), (8, 9, 10, 11), (12, 13, 14, 15))),
        )

        def payload(values, inactive):
            return "".join(f"{values[lane]:08b}" if lane in values else inactive*8
                           for lane in reversed(range(8)))

        for (size, spans), partial, corrupt in product(cases, (False, True), (False, True)):
            with self.subTest(size=size, spans=spans, partial=partial, corrupt=corrupt):
                rows, memory, events = [], {}, []
                for ch in ("w", "r"):
                    rows.append({"a"+ch+"valid": 1, "a"+ch+"size": size,
                                 "a"+ch+"addr": spans[0][0], "a"+ch+"len": len(spans)-1})
                    for j, span in enumerate(spans):
                        row = {ch+"valid": 1, ch+"last": int(j == len(spans)-1)}
                        if ch == "w":
                            enabled = span[::2] if partial else span
                            row["wstrb"] = sum(1 << (a % 8) for a in enabled)
                            memory.update({a: 0xa0+a for a in enabled})
                            values = {a % 8: memory[a] for a in enabled}
                        else:
                            values = {a % 8: memory.get(a, 0x55) for a in span}
                            if corrupt:
                                addr = span[0]
                                values[addr % 8] ^= 1
                                events.append((len(rows)+3, addr, j+1, memory[addr],
                                               memory[addr] ^ 1, response_edge))
                        for ready, inactive in ((0, "x"), (0, "z"), (1, "1")):
                            rows.append({**row, ch+"ready": ready,
                                         ch+"data": payload(values, inactive)})
                    if ch == "w":
                        rows.append(dict(bvalid=1))
                        response_edge = len(rows)
                result = inspect(self.trace(*rows, bits=64), readback=True)
                self.assertEqual(result["stats"]["checked_bytes"], len(memory))
                self.assertEqual(result["stats"]["skipped_bytes"],
                                 sum(map(len, spans))-len(memory))
                self.assertEqual(result["counts"], {"readback": len(events)} if events else {})
                self.assertEqual([(e["edge"], e["address"], e["beat"], e["expected"],
                                   e["actual"], e["write_response_edge"])
                                  for e in result["events"]], events)
                self.assertEqual([t["received"] for t in result["transactions"]],
                                 [len(spans), len(spans)])
                self.assertFalse(result["held"])
                self.assertFalse(any(result["pending"].values()))

    def test_narrow_lane_changes_after_bus_word_rollover(self):
        for ch in ("w", "r"):
            with self.subTest(channel=ch):
                address = {"a"+ch+"valid": 1, "a"+ch+"size": 1,
                           "a"+ch+"addr": 7, "a"+ch+"len": 1}
                first = {ch+"valid": 1, "wstrb": 128}
                hold = {ch+"valid": 1, ch+"last": 1, ch+"ready": 0,
                        "wstrb": 3, ch+"data": 0x1234}
                accept = {**hold, ch+"ready": 1, ch+"data": 0xff00000000001334}
                wave = self.trace(address, first, hold, accept, dict(bvalid=int(ch == "w")),
                                  bits=64)
                result = inspect(wave)
                self.assertEqual(result["counts"], {"changed": 1})
                self.assertEqual(result["events"], [dict(edge=4, time=35, channel=ch,
                                 kind="changed", changes={ch+"data": [0x1234, 0x1334]})])

    def test_stalled_unaligned_active_unknown(self):
        for ch in ("w", "r"):
            for unknown in ("x", "z"):
                with self.subTest(channel=ch, unknown=unknown):
                    address = {"a"+ch+"valid": 1, "a"+ch+"size": 2, "a"+ch+"addr": 7}
                    hold = {ch+"valid": 1, ch+"ready": 0, ch+"last": 1, "wstrb": 128,
                            ch+"data": unknown*8 + "0"*56}
                    result = inspect(self.trace(address, hold, bits=64))
                    self.assertEqual(result["counts"], {"unknown": 1})
                    self.assertEqual(result["events"], [dict(edge=2, time=15, channel=ch,
                                     kind="unknown", signal=ch+"data", lane=7)])

    def test_unaligned_page_end_and_illegal_strobe(self):
        for beats in (1, 2):
            rows = [dict(awvalid=1, awsize=1, awaddr=4095, awlen=beats-1),
                    dict(wvalid=1, wstrb=0xc0, wlast=int(beats == 1))]
            if beats == 2:
                rows.append(dict(wvalid=1, wstrb=3, wlast=1))
            rows.append(dict(bvalid=1))
            result = inspect(self.trace(*rows, bits=64))
            expected = {"wstrb": 1}
            if beats == 2:
                expected["boundary_4k"] = 1
            self.assertEqual(result["counts"], expected)
            self.assertEqual(result["events"][-1], dict(edge=2, time=15, channel="w",
                             kind="wstrb", address=4095, data_edge=2, allowed=128, actual=192))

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
