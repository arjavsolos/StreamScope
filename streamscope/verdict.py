"""Separate observed evidence from the CLI's choice of regression gates."""


def verdict(failed=False, incomplete=False):
    if failed:
        return "FAIL"
    return "INCONCLUSIVE" if incomplete else "PASS"


def classify(counts, incomplete=False, failed=False):
    for kind, count in counts.items():
        if count:
            if kind.startswith("unknown") or kind == "pending":
                incomplete = True
            else:
                failed = True
    return verdict(failed, incomplete)
