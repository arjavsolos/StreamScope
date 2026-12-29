"""Replay pinned third-party waveforms without executing upstream code."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

from streamscope.analyze import analyze

MANIFEST = Path(__file__).with_name("captures.json")


def verify(path, case):
    if hashlib.sha256(path.read_bytes()).hexdigest() != case["sha256"]:
        raise ValueError(f"Checksum mismatch for {path}. Remove this cache entry and fetch again.")


def acquire(case, cache, offline):
    target = cache / (case["name"] + ".vcd")
    if not target.exists():
        if offline:
            raise FileNotFoundError(f"Missing offline capture {target}")
        cache.mkdir(parents=True, exist_ok=True)
        url = "https://raw.githubusercontent.com/{repo}/{ref}/{path}".format(**case)
        with NamedTemporaryFile(dir=cache, delete=False) as output:
            staging = Path(output.name)
        try:
            subprocess.run(["curl", "--fail", "--show-error", "--silent", "--retry", "3",
                            "--max-time", "30", "--max-filesize", "1048576",
                            "--output", str(staging), url], check=True, timeout=150)
            verify(staging, case)
            staging.replace(target)
        finally:
            staging.unlink(missing_ok=True)
    verify(target, case)
    return target


def check(path, case):
    report = analyze(path, interfaces=[case["port"]], limit=len(case["events"])+1)
    stream, = report["streams"]
    actual = dict(verdict=report["verdict"], beats=stream["stats"]["beats"],
                  stalls=stream["stats"]["stalled"],
                  events=[[e["edge"], e["kind"]] for e in stream["events"]])
    expected = {key: case[key] for key in actual}
    if actual != expected:
        raise AssertionError(f"{case['name']} {case['port']}: expected {expected}, got {actual}")
    return actual


def run(cache, offline=False):
    cases = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not cases or len({case["name"] for case in cases}) != len(cases):
        raise ValueError("Expected unique names in a nonempty capture manifest")
    results = {}
    for case in cases:
        path = acquire(case, cache, offline)
        results[case["name"]] = check(path, case)
    return dict(repositories=len({c["repo"] for c in cases}), captures=len(results),
                observations=sum(len(r["events"]) for r in results.values()), results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=Path("build/validation"))
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.cache, args.offline), sort_keys=True))
