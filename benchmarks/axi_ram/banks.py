"""Verify response order directly from the banked RAM handshake log."""
import json
import sys
from pathlib import Path


def check(directory, inject):
    report = json.loads((directory / "result.json").read_text())
    log = iter((directory / "edges.txt").read_text().splitlines())
    previous = 0

    def accept(channel, slot):
        nonlocal previous
        row = next(log, "").split()
        if (len(row) != 3 or row[0] != channel or int(row[2]) != slot % 16
                or int(row[1]) <= previous):
            raise SystemExit(f"{directory}: expected {channel} for burst {slot}, got {row}")
        previous = int(row[1])
        return previous

    transactions, faults = [], []
    for first in range(0, 32, 2):
        pair = (first, first+1)
        writes = {i: (accept("aw", i), accept("w", i)) for i in pair}
        responses = {i: accept("b", i) for i in reversed(pair)}
        reads = {i: accept("ar", i) for i in pair}
        for beat in range(4):
            # Check every beat, including those without a completion event.
            ends = {i: accept("r", i) for i in reversed(pair)}

        for channel, completions in (("aw", responses), ("ar", ends)):
            for i in reversed(pair):
                start = writes[i][0] if channel == "aw" else reads[i]
                tx = dict(channel=channel, id=i % 16, address=64*i, beats=4,
                          received=4, errors=0, burst=1, bytes_per_beat=4,
                          address_edge=start, response_edge=completions[i],
                          cycles=completions[i]-start)
                if channel == "aw":
                    tx["last_data_edge"] = writes[i][1]
                elif inject:
                    faults.append(dict(channel="r", kind="readback", beat=4, id=i % 16,
                                       address=64*i+13, expected=i, actual=i ^ 1,
                                       edge=ends[i], write_response_edge=responses[i]))
                transactions.append(tx)

    stats = dict(reads=32, writes=32, peak_reads=2, peak_writes=2,
                 errors=0, checked_bytes=512, skipped_bytes=0)
    if (next(log, None) is not None or any(report["stats"][k] != v for k, v in stats.items())
            or report["held"] or report["outstanding"] or any(report["pending"].values())
            or report["counts"] != ({"readback": 32} if inject else {})
            or report["verdict"] != ("FAIL" if inject else "PASS")):
        raise SystemExit(f"{directory}: unexpected totals {report['stats']} {report['counts']}")
    for key, expected in (("transactions", transactions), ("events", faults)):
        if len(report[key]) != len(expected):
            raise SystemExit(f"{directory}: wrong {key} count")
        for actual, wanted in zip(report[key], expected):
            if any(actual[k] != v for k, v in wanted.items()):
                raise SystemExit(f"{directory}: {actual} != {wanted}")
    print(f"PASS {directory}: 16 reversed pairs, 128 interleaved beats, {len(faults)} faults")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    check(root / "banks-clean", False)
    check(root / "banks-fault", True)
