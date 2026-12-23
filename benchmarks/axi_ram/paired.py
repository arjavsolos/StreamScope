"""Check paired AXI bursts against the external RAM's handshake log."""
import json
import sys
from pathlib import Path


def check(directory, inject):
    report = json.loads((directory / "result.json").read_text())
    edges = {ch: [] for ch in ("aw", "w", "b", "ar", "r")}
    for line in (directory / "edges.txt").read_text().splitlines():
        channel, edge = line.split()
        edges[channel].append(int(edge))

    # First burst in each pair fits in the RAM's single response register.
    lengths = [length for pair in range(32) for length in (1, 2 + pair % 7)]
    for channel, samples in edges.items():
        expected = sum(lengths) if channel == "r" else len(lengths)
        if len(samples) != expected:
            raise SystemExit(f"{directory}: wrong {channel} handshake count")

    # The pipeline writes pair k while reading pair k-1. Both second
    # addresses must be accepted strictly before either first response.
    for i in range(2, len(lengths), 2):
        start = max(edges["aw"][i+1], edges["ar"][i-1])
        stop = min(edges["b"][i], edges["r"][sum(lengths[:i-2])])
        if start >= stop:
            raise SystemExit(f"{directory}: missing four-way overlap at pair {i//2}")

    stats = report["stats"]
    expected_stats = dict(reads=64, writes=64, peak_reads=2, peak_writes=2,
                          errors=0, checked_bytes=4*sum(lengths), skipped_bytes=0)
    if (any(stats[k] != v for k, v in expected_stats.items()) or
            report["held"] or report["outstanding"] or any(report["pending"].values()) or
            report["verdict"] != ("FAIL" if inject else "PASS") or
            report["counts"] != ({"readback": 32} if inject else {})):
        raise SystemExit(f"{directory}: unexpected totals {stats} {report['counts']}")

    txs = report["transactions"]
    if len(txs) != 2*len(lengths):
        raise SystemExit(f"{directory}: wrong transaction count")
    faults = []
    for ch in ("aw", "ar"):
        completed = [tx for tx in txs if tx["channel"] == ch]
        if len(completed) != len(lengths):
            raise SystemExit(f"{directory}: wrong {ch} completion count")
        offset = 0
        for n, (tx, count) in enumerate(zip(completed, lengths)):
            first = edges[ch][n]
            last = edges["b"][n] if ch == "aw" else edges["r"][offset+count-1]
            slot = n-1 if n % 4 == 3 else n
            tid = (slot + (5 if ch == "ar" else 0)) % 16
            expected = dict(id=tid, address=n*64, beats=count, received=count,
                            bytes_per_beat=4, burst=1, errors=0, address_edge=first,
                            response_edge=last, cycles=last-first)
            if ch == "aw":
                expected["last_data_edge"] = edges["w"][n]
            elif inject and n % 2:
                # The second byte of the first word encodes the burst index.
                faults.append(dict(channel="r", kind="readback", beat=1, id=tid,
                                   edge=edges["r"][offset], address=n*64+1,
                                   expected=n, actual=n ^ 1, write_response_edge=edges["b"][n]))
            if any(tx[k] != v for k, v in expected.items()):
                raise SystemExit(f"{directory}: {ch} burst {n}: {tx} != {expected}")
            offset += count

    if len(report["events"]) != len(faults):
        raise SystemExit(f"{directory}: wrong fault count")
    for event, expected in zip(report["events"], faults):
        if any(event[k] != v for k, v in expected.items()):
            raise SystemExit(f"{directory}: {event} != {expected}")
    print(f"PASS {directory}: 128 bursts, 31 four-way overlaps, {len(faults)} faults")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    check(root / "paired", False)
    check(root / "paired_fault", True)
