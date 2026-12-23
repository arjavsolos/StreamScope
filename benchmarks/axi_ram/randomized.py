"""Seeded AXI4 burst regression against a byte-addressed reference RAM."""
import json
import random
import subprocess
import sys
from pathlib import Path


def generate(path, seed, inject):
    rng = random.Random(seed)
    memory = bytearray(256)
    owner = [None] * len(memory)
    bursts, faults = [], []
    with path.open("w") as vectors:
        print(65, file=vectors)
        for n in range(65):
            # Initialize every lane before issuing overlapping partial writes.
            count = rng.randint(1, 32) if n else 64
            base = 4 * rng.randint(0, 64 - count)
            wid, rid = rng.randrange(16), rng.randrange(16)
            bursts.append((base, count, wid, rid, 4))
            print(base, count, wid, rid, rng.randrange(6), 2, file=vectors)
            target = rng.randrange(count)
            for j in range(count):
                start = base + 4 * j
                data = rng.getrandbits(32)
                mask = rng.randrange(16) if n else 15
                lane = rng.randrange(4)
                bit = 1 << rng.randrange(8)
                corrupt = n % 4 == 1 and j == target
                if corrupt:
                    # Alternate between an updated byte and a preserved byte.
                    if n % 8 == 1:
                        mask &= ~(1 << lane)
                    else:
                        mask |= 1 << lane
                for k, value in enumerate(data.to_bytes(4, "little")):
                    if mask & (1 << k):
                        memory[start + k] = value
                        owner[start + k] = n
                expected = int.from_bytes(memory[start:start + 4], "little")
                flip = 0
                if inject and corrupt:
                    flip = bit << (8 * lane)
                    addr = start + lane
                    faults.append((n, j, addr, memory[addr], memory[addr] ^ bit, owner[addr]))
                print(f"{data:x} {mask:x} {expected:x} {flip:x}",
                      rng.randrange(4), rng.randrange(5), file=vectors)
    return bursts, faults


def generate_narrow(path, seed, inject):
    """Exercise every start lane with both newly written and preserved bytes."""
    rng = random.Random(seed)
    memory = bytearray(64)
    owner = [None] * len(memory)
    bursts, faults = [], []
    # Initialize RAM, sweep the first and last beats, then audit all bytes
    # with a zero-strobe write followed by a full-width read.
    sweep = [(offset, size, 8) for size in range(3) for offset in range(4)]
    schedule = [(0, 2, 16), *sweep, *sweep, (0, 2, 16)]
    with path.open("w") as vectors:
        print(len(schedule), file=vectors)
        for n, (base, size, count) in enumerate(schedule):
            width = 1 << size
            wid, rid = rng.randrange(16), rng.randrange(16)
            bursts.append((base, count, wid, rid, width))
            print(base, count, wid, rid, 3, size, file=vectors)
            target = 0 if n <= len(sweep) else count - 1
            target_addr = None
            beats = []
            for j in range(count):
                # Group bytes by aligned transfer, clipping the first group.
                group = (base // width + j) * width
                active = range(max(group, base), group + width)
                word = group & ~3
                data = rng.getrandbits(32)
                flip = 0
                if n == 0:
                    mask = 15
                elif n == len(schedule) - 1:
                    mask = 0
                else:
                    allowed = sum(1 << (addr % 4) for addr in active)
                    mask = rng.randrange(16) & allowed
                    if j == target:
                        target_addr = active[0] if j == 0 else active[-1]
                        lane = target_addr % 4
                        if j == 0:
                            mask |= 1 << lane
                        else:
                            mask &= ~(1 << lane)
                        if inject:
                            flip = 1 << (8 * lane)
                    # Inactive read lanes must never cause a diagnostic.
                    if inject:
                        flip |= sum(1 << (8*k) for k in range(4) if not (allowed >> k & 1))
                for k, value in enumerate(data.to_bytes(4, "little")):
                    if mask >> k & 1:
                        memory[word+k] = value
                        owner[word+k] = n
                beats.append((word, data, mask, flip))
            # All writes finish before the first read. Multiple beats can
            # therefore return the same final 32-bit word.
            for j, (word, data, mask, flip) in enumerate(beats):
                expected = int.from_bytes(memory[word:word+4], "little")
                if inject and j == target and target_addr is not None:
                    source = owner[target_addr]
                    if source is None or (source == n) != (j == 0):
                        raise ValueError(f"Unexpected source for burst {n}, byte {target_addr}")
                    old = memory[target_addr]
                    faults.append((n, j, target_addr, old, old ^ 1, source))
                print(f"{data:x} {mask:x} {expected:x} {flip:x}", j % 3, 2 + j % 3, file=vectors)
    return bursts, faults


def check(directory, bursts, faults):
    report = json.loads((directory / "result.json").read_text())
    stats = report["stats"]
    total = sum(count * width - base % width for base, count, _, _, width in bursts)
    if (report["verdict"] != ("FAIL" if faults else "PASS") or
            report["counts"] != ({"readback": len(faults)} if faults else {}) or
            stats["checked_bytes"] != total or stats["skipped_bytes"] or
            any(report["pending"].values()) or report["held"]):
        raise SystemExit(f"{directory}: unexpected totals {stats} {report['counts']}")

    edges = iter((directory / "edges.txt").read_text().splitlines())

    def accept(channel):
        record = next(edges, "").split()
        if len(record) != 2 or record[0] != channel:
            raise SystemExit(f"{directory}: expected {channel}, got {record}")
        return int(record[1])

    responses, reads = [], []
    txs = report["transactions"]
    if len(txs) != 2 * len(bursts):
        raise SystemExit(f"{directory}: wrong transaction count")
    for n, (base, count, wid, rid, width) in enumerate(bursts):
        aw, w, b, ar = accept("aw"), accept("w"), accept("b"), accept("ar")
        responses.append(b)
        reads.append([accept("r") for _ in range(count)])
        for tx, channel, tid, first, last in (
                (txs[2*n], "aw", wid, aw, b),
                (txs[2*n+1], "ar", rid, ar, reads[-1][-1])):
            expected = dict(channel=channel, id=tid, address=base, beats=count,
                            received=count, bytes_per_beat=width, burst=1, errors=0,
                            address_edge=first, response_edge=last, cycles=last-first)
            if channel == "aw":
                expected["last_data_edge"] = w
            if any(tx[key] != value for key, value in expected.items()):
                raise SystemExit(f"{directory}: burst {n}: {tx} != {expected}")
    if next(edges, None) is not None or len(report["events"]) != len(faults):
        raise SystemExit(f"{directory}: extra handshakes or wrong event count")
    for event, (n, j, addr, old, new, source) in zip(report["events"], faults):
        expected = dict(channel="r", kind="readback", id=bursts[n][3], beat=j+1,
                        edge=reads[n][j], address=addr, expected=old, actual=new,
                        write_response_edge=responses[source])
        if any(event[key] != value for key, value in expected.items()):
            raise SystemExit(f"{directory}: {event} != {expected}")
    print(f"PASS {directory}: {len(txs)} bursts, {total} bytes, {len(faults)} faults")


def run(root, seed, inject, generator):
    directory = root / f"seed-{seed}-{'corrupt' if inject else 'clean'}"
    directory.mkdir(exist_ok=True)
    bursts, faults = generator(directory / "vectors.txt", seed, inject)
    subprocess.run(["../obj/Vbench", "+vectors"], cwd=directory, check=True)
    result = directory / "result.json"
    result.unlink(missing_ok=True)
    with (directory / "check.log").open("w") as log:
        rc = subprocess.run([sys.executable, "-m", "streamscope", "axi4",
                             str(directory / "bus.vcd"), "--clock", "bench.clk",
                             "--reset-n", "bench.reset_n", "--interface", "bench.s_axi",
                             "--strict", "--readback", "--require-drained", "--fail-on-error",
                             "--limit", "256", "--json", str(result)], stdout=log).returncode
    if rc != int(bool(faults)):
        raise SystemExit(f"{directory}: unexpected CLI exit {rc}")
    check(directory, bursts, faults)


if __name__ == "__main__":
    for seed, generator in ((1704, generate), (1705, generate), (1707, generate_narrow)):
        for inject in (False, True):
            run(Path(sys.argv[1]), seed, inject, generator)
