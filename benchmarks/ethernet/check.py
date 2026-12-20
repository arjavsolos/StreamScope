"""Independent scoreboard for the 8-bit Ethernet insertion benchmark."""
import json
from pathlib import Path
import zlib

root = Path("build/eth")
report = json.loads((root/"result.json").read_text())
capture = (root/"frames.hex").read_text()
frames = capture.splitlines()
if not capture.endswith("\n") or len(frames)!=67:
    raise SystemExit("Expected exactly 67 complete frames")

sizes = range(14,81)
for size,line in zip(sizes,frames):
    payload = bytes((size+13*i)%256 for i in range(size))
    padded = payload.ljust(60,b"\0")
    expected = padded + zlib.crc32(padded).to_bytes(4,"little")
    actual = bytes.fromhex(line)
    if actual != expected:
        raise SystemExit(f"Frame of input length {size} failed payload, padding or CRC check")

streams = {p["name"]:p for p in report["streams"]}
for side,total in [("s",sum(sizes)),("m",sum(max(60,n)+4 for n in sizes))]:
    port = streams[f"ethernet.{side}_axis"]
    stats = port["stats"]
    if (stats["packets"],stats["bytes"],stats["beats"])!=(67,total,total):
        raise SystemExit(f"Unexpected {side} totals {stats}")
    if port["counts"] or port["pending"] or not stats["stalled"]:
        raise SystemExit(f"Unexpected {side} protocol results")
    print(side,stats)
print("PASS 67 frames including padding, payload and CRC-32")

# Replay actual accepted frame contents with one controlled bit change per run.
from streamscope.transform import TransformTracker


def beat(byte, last):
    return dict(tdata=byte,tlast=last,tkeep=1,tstrb=1)


frame = bytes.fromhex(frames[0])
for offset,region in [(0,"payload"),(20,"padding"),(63,"FCS")]:
    tracker = TransformTracker("input","output",128,"ethernet")
    for i in range(14):
        tracker.step(i+1,False,beat((14+13*i)%256,i==13),{})
    for i,byte in enumerate(frame):
        tracker.step(i+15,False,{},beat(byte ^ int(i==offset),i==63))
    problem = tracker.problem
    if not problem or (problem["region"],problem["byte_offset"])!=(region,offset):
        raise SystemExit(f"Wrong diagnosis for {region}: {problem}")
    print("PASS",problem["reason"])
