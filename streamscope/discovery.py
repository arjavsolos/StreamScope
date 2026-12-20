"""Suggest generic ready/valid triplets without changing AXI discovery."""
from collections import defaultdict
import re


def suggest(wave):
    groups = defaultdict(lambda: defaultdict(list))
    for path in wave.names:
        scope, _, signal = path.rpartition(".")
        match = re.fullmatch(r"(?:(.+)_)?(valid|ready|data)", signal, re.I)
        if match:
            prefix, role = match.groups()
            groups[scope, prefix or ""][role.lower()].append(path)

    seen, result = set(), {}
    for (scope, prefix), pins in groups.items():
        if not pins["valid"] or not pins["data"]:
            continue
        # On module ports, READY travels opposite to VALID and DATA.
        opposite = {"i": "o", "o": "i", "I": "O", "O": "I"}.get(prefix)
        ready = groups.get((scope, opposite), {}).get("ready", []) if opposite else pins["ready"]
        if any(len(paths) != 1 for paths in (ready, pins["valid"], pins["data"])):
            continue
        mapping = dict(tvalid=pins["valid"][0], tready=ready[0], tdata=pins["data"][0])
        key = tuple(wave.names[path] for path in mapping.values())
        if key in seen or key[0] == key[1]:
            continue
        label = ".".join(filter(None, (scope, prefix))) or "stream"
        if label in result:
            raise ValueError(f"Ambiguous interface {label}, supply an explicit map")
        try:
            list(wave.mapped_ports({label: mapping}))
        except ValueError:
            continue
        seen.add(key)
        result[label] = mapping
    return result
