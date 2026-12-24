"""Compare both APB reports with simulator access samples and planned data."""
import json
import sys
from pathlib import Path


def check(directory, downstream_half_period):
    transfers = {"s": [], "m": []}
    waits = 0
    forwarded = False
    for line in (directory / "access.txt").read_text().splitlines():
        side, edge, ready = line.split()
        edge = int(edge)
        if side == "m":
            if ready != "1" or forwarded or not waits:
                raise SystemExit(f"{directory}: unexpected downstream access at {edge}")
            forwarded = True
        elif side == "s" and ready == "0":
            waits += 1
            continue
        elif side != "s" or ready != "1" or not forwarded:
            raise SystemExit(f"{directory}: invalid access sequence at {line}")

        n = len(transfers[side])
        index = n if n < 64 else 127-n
        half_period = 5 if side == "s" else downstream_half_period
        transfers[side].append(dict(edge=edge, time=(2*edge-1)*half_period,
                                    address=4*index, write=int(n < 64), data=0xcafe0000+index,
                                    wait=waits if side == "s" else 0, error=0))
        if side == "s":
            waits = 0
            forwarded = False

    if waits or forwarded or any(len(group) != 128 for group in transfers.values()):
        raise SystemExit(f"{directory}: incomplete simulator log")
    for side, expected in transfers.items():
        report = json.loads((directory / f"{side}.json").read_text())
        delays = [tx["wait"] for tx in expected]
        stats = dict(reads=64, writes=64, slave_errors=0, waits=sum(delays), longest=max(delays))
        if (report["verdict"] != "PASS" or report["pending"] or report["counts"]
                or report["events"] or report["name"] != f"bench.{side}"
                or any(report["stats"][k] != v for k, v in stats.items())
                or len(report["transactions"]) != len(expected)):
            raise SystemExit(f"{directory}/{side}: unexpected report totals {report['stats']}")
        for n, (actual, wanted) in enumerate(zip(report["transactions"], expected)):
            if any(actual[k] != v for k, v in wanted.items()):
                raise SystemExit(f"{directory}/{side} transfer {n}: {actual} != {wanted}")
    return sum(tx["wait"] for tx in transfers["s"])


if __name__ == "__main__":
    root = Path(sys.argv[1])
    fast = check(root / "fast", 2)
    slow = check(root / "slow", 8)
    if not 0 < fast < slow:
        raise SystemExit(f"Expected more waits with a slower memory clock: {fast}, {slow}")
    print(f"PASS 256 APB transfers across two clocks, {fast} fast and {slow} slow waits")
