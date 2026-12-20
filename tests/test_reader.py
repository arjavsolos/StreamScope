"""Replay simulated AXI reads through a file-backed UIO register map."""
import json
from pathlib import Path
import struct
import subprocess
import tempfile

trace = json.loads(Path("build/trace.json").read_text())
assert trace["samples"][222][1] == 79
assert trace["samples"][223][1] == 111
assert trace["samples"][222][0] ^ trace["samples"][223][0] == 1

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "uio"
    def run(action, expected=0):
        result = subprocess.run(["build/read_trace", path, action], capture_output=True)
        assert result.returncode == expected, result.stderr
        return result.stdout

    page = bytearray(4096)
    path.write_bytes(page)
    run("read", 1)
    struct.pack_into("<4I", page, 0, 0x53535431, 0x10009, 260, 32)
    for i, sample in enumerate(trace["samples"]):
        struct.pack_into("<II", page, 2048 + i*8, *sample)
    path.write_bytes(page)
    run("demo", 1)
    assert json.loads(run("read")) == dict(trace, simulated=False, demo=False)
    run("arm")
    assert path.read_bytes()[:4] == bytes([1,0,0,0])
    path.write_bytes(page)
    run("manual")
    assert path.read_bytes()[0] == 2
    page[4] |= 16
    path.write_bytes(page)
    assert json.loads(run("demo"))["demo"]
    assert path.read_bytes()[0] == 13
print("PASS Linux reader against simulated register map")
