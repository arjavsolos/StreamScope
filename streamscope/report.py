"""Portable offline report. Signal names and labels are untrusted text."""
import json
from pathlib import Path


def render(report, template="viewer.html"):
    def safe(value):
        if isinstance(value, dict):
            return {k:safe(v) for k,v in value.items()}
        if isinstance(value, list):
            return [safe(v) for v in value]
        if isinstance(value, int) and value >= 2**53:
            return str(value)
        return value

    data = json.dumps(safe(report), separators=(",", ":")).replace("<", "\\u003c")
    return Path(__file__).with_name(template).read_text(encoding="utf-8").replace(
        "/*REPORT*/", data)
