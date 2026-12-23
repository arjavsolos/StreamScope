"""Compare both APB policy reports against the scheduled transfers."""
import json
import sys
from pathlib import Path


def check(path, verdict):
    report = json.loads(path.read_text())
    if report["verdict"] != verdict or report["counts"] or report["pending"]:
        raise SystemExit(f"Unexpected protocol or policy result in {path}")
    stats = dict(active=2433, reads=128, writes=128, waits=1920, longest=15, slave_errors=128)
    if report["stats"] != stats or len(report["transactions"]) != 256:
        raise SystemExit(f"Unexpected totals in {path}: {report['stats']}")

    edge = 3  # reset
    for index, tx in enumerate(report["transactions"]):
        group, op = divmod(index, 4)
        word = 0xA50F0000 + group
        data = (word, word ^ 0xFFFFFFFF, 0xDEADBEEF, word)[op]
        wait = (3 * group + 5 * op) % 16
        edge += 2 + wait
        expected = (edge, 12, int(op < 2), data, wait, int(op in (1, 2)))
        actual = tuple(tx[key] for key in ("edge", "address", "write", "data", "wait", "error"))
        if actual != expected:
            raise SystemExit(f"{path} transfer {index}: got {actual}, expected {expected}")


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    check(directory / "waits.json", "PASS")
    check(directory / "rejected.json", "FAIL")
    print("PASS 256 APB transfers, 0-15 wait cycles, 128 expected slave errors")
