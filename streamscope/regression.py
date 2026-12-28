"""Compare matching interface names and widths on comparable workloads."""
import json
import math


def read_report(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or not isinstance(data.get("streams"),list) or not data["streams"]:
        raise ValueError(f"Expected stream report in {path}")
    result = {}
    for entry in data["streams"]:
        try:
            stats = entry["stats"]
            name, width = entry["name"], entry["width"]
            nums = [stats[k] for k in ("beats","cycles","longest","unknown")]
            counts = list(entry["counts"].values())
        except (TypeError, KeyError, AttributeError) as exc:
            raise ValueError("Invalid report schema") from exc
        if (not isinstance(name,str) or name in result or type(width)!=int or width<1 or
                any(type(v)!=int or v<0 for v in nums+counts) or
                not stats["cycles"] or max(nums)>stats["cycles"]):
            raise ValueError("Missing active cycles or invalid metrics")
        if not isinstance(entry.get("signals"), dict) or "reset_schedule" not in entry:
            raise ValueError("Rebuild reports to include signal and reset evidence")
        if any(type(entry.get(key)) is not bool for key in ("pending","open_packet")):
            raise ValueError("Incomplete report metadata")
        schema = (width, entry["signals"], entry["reset_schedule"])
        result[name] = (schema,100*(stats["beats"]/stats["cycles"]),stats["longest"],
                        sum(counts), stats["unknown"], entry["counts"], entry["pending"] or entry["open_packet"])
    paths = data.get("paths", [])
    if not isinstance(paths, list):
        raise ValueError("Invalid tracked paths")
    tracked = {}
    for link in paths:
        if not isinstance(link, dict):
            raise ValueError("Invalid tracked path")
        key = (link.get("source"), link.get("sink"), link.get("transform", ""))
        if (not all(isinstance(k, str) for k in key) or key[0] not in result
                or key[1] not in result or type(link.get("pending")) is not int
                or link["pending"] < 0 or "first_problem" not in link):
            raise ValueError("Invalid tracked path evidence")
        incomplete = link["pending"] or link.get("incomplete_input")
        tracked[key] = bool(tracked.get(key) or link["first_problem"] is not None or incomplete)
    return result, tracked


def compare(before, after, drop=0, growth=0):
    if not math.isfinite(drop) or not 0<=drop<=100 or growth<0:
        raise ValueError("Invalid regression budget")
    base, old_paths = read_report(before)
    now, new_paths = read_report(after)
    failures = []
    if not old_paths and not new_paths:
        print("Interface metrics only. Use diff for transfer contents.")
    for key in sorted(old_paths.keys() | new_paths.keys()):
        label = f"{key[0]} → {key[1]}"
        if key not in old_paths or key not in new_paths:
            failures.append(f"{label} tracked path configuration changed")
        elif old_paths[key] or new_paths[key]:
            failures.append(f"{label} failed or incomplete tracked path in baseline or current run")
    for name in sorted(base.keys() | now.keys()):
        if name not in base or name not in now or base[name][0]!=now[name][0]:
            failures.append(f"{name} interface, signal widths or reset schedule changed")
            continue
        _, rate, stall, events, unknown, kinds, pending = now[name]
        _, old_rate, old_stall, old_events, old_unknown, old_kinds, old_pending = base[name]
        print(f"{name} utilization {old_rate:.2f}% → {rate:.2f}% | peak stall "
              f"{old_stall} → {stall} | findings {old_events} → {events}")
        if not rate or not old_rate:
            failures.append(f"{name} no accepted transfers in baseline or current run")
        if rate+drop+1e-10 < old_rate:
            failures.append(f"{name} utilization dropped")
        if stall > old_stall+growth:
            failures.append(f"{name} longest stall increased")
        if pending or old_pending:
            failures.append(f"{name} pending offer or packet")
        for kind, count in kinds.items():
            if count > old_kinds.get(kind, 0):
                failures.append(f"{name} more {kind} findings")
        if unknown or old_unknown:
            failures.append(f"{name} contains unknown samples")
    return failures
