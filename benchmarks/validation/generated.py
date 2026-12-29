"""Reproducible AXI-Stream trials with expectations defined before encoding."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from streamscope.analyze import analyze
from streamscope.transactions import record

CONTROLS = ("stable", "masked_noise", "reset")
FAULTS = ("withdrawn", "control", "payload", "qualifier")
CASES = CONTROLS + FAULTS + ("unknown",)


def trial(seed, case):
    rng = random.Random(seed)
    lanes = (1, 2, 4, 8, 16)[seed % 5]
    if case == "masked_noise":
        lanes = max(2, lanes)
    lane = rng.randrange(lanes)
    mask = 1 << lane
    word = rng.getrandbits(8 * lanes)
    flip = 1 << (8 * lane + rng.randrange(8))
    noise = rng.getrandbits(8 * lanes) & ~(255 << (lane * 8))
    noise |= 1 << (8 * ((lane + 1) % lanes))
    wait = rng.randint(1, 17)
    before = rng.randrange(1, 5)
    after = rng.randrange(1, 5)
    # reset_n, valid, ready, last, keep, strb, data
    reset = (0, 0, 0, 0, 0, 0, 0)
    idle = (1, 0, 1, 0, 0, 0, 0)
    rows = [reset]
    expected = []

    def packets(count):
        for _ in range(count):
            value = rng.getrandbits(8 * lanes)
            rows.extend([idle] * rng.randrange(3))
            rows.append((1, 1, 1, 1, (1 << lanes)-1, (1 << lanes)-1, value))
            expected.append((len(rows), 0, hex(value)))

    packets(before)
    held = (1, 1, 0, 1, mask, mask, word)
    rows.extend([held] * wait)
    edge = len(rows) + 1
    if case == "reset":
        rows.append(reset)
    elif case == "withdrawn":
        rows.append(idle)
    elif case == "unknown":
        rows.append((1, 1, 1, 1, mask, mask, "x"))
    else:
        accepted = word
        if case == "payload":
            accepted ^= flip
        if case == "masked_noise":
            accepted ^= noise
        last = int(case != "control")
        rows.append((1, 1, 1, last, mask, mask, accepted))
        expected.append((edge, wait, hex(accepted & (255 << (lane * 8)))))
        if case == "qualifier":
            edge += 1
            rows.append((1, 1, 1, 1, 0, mask, 0))
            expected.append((edge, 0, "0x0"))
    packets(after)
    events = [] if case in CONTROLS else [(edge, case)]
    verdict = "PASS" if case in CONTROLS else "INCONCLUSIVE" if case == "unknown" else "FAIL"
    return lanes, rows, (verdict, events, expected)


def encode(path, lanes, rows):
    with path.open("x", encoding="ascii") as f:
        print("$timescale 1ns $end\n$scope module tb $end", file=f)
        for code, name, width in zip("crvylksd",
                ("clk","reset_n","a_tvalid","a_tready","a_tlast","a_tkeep","a_tstrb","a_tdata"),
                (1, 1, 1, 1, 1, lanes, lanes, 8 * lanes)):
            print(f"$var wire {width} {code} {name} $end", file=f)
        print("$upscope $end\n$enddefinitions $end", file=f)
        for i, (rst, valid, ready, last, keep, strobe, data) in enumerate(rows):
            bits = data if isinstance(data, str) else format(data, "b")
            print(f"#{i*10} 0c {rst}r {valid}v {ready}y {last}l b{keep:b} k b{strobe:b} s b{bits} d",
                  f"\n#{i*10+5} 1c", file=f)


def run(seed, rounds):
    if rounds < 1:
        raise ValueError("Choose at least one round")
    counts = Counter()
    for number in range(seed, seed + rounds):
        for case in CASES:
            lanes, rows, expected = trial(number, case)
            with TemporaryDirectory() as tmp:
                wave = Path(tmp)/"test.vcd"
                encode(wave, lanes, rows)
                with record(wave.with_suffix(".db")) as writer:
                    report = analyze(wave, writer=writer, limit=0)
                    events = list(writer.db.execute("SELECT edge,kind FROM protocol ORDER BY edge,kind"))
                    beats = list(writer.db.execute("SELECT edge,wait,data FROM beats ORDER BY beat"))
                actual = (report["verdict"], events, beats)
                if actual != expected:
                    raise AssertionError(f"seed={number} case={case} expected={expected} actual={actual}")
                counts[case] += 1
    return dict(seed=seed, rounds=rounds, cases=dict(counts), clean=rounds*len(CONTROLS),
                injected=rounds*len(FAULTS), inconclusive=rounds, total=sum(counts.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=413)
    parser.add_argument("--rounds", type=int, default=64)
    args = parser.parse_args()
    print(json.dumps(run(args.seed, args.rounds), sort_keys=True))
