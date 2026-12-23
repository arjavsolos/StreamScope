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
    return result


def compare(before, after, drop=0, growth=0):
    if not math.isfinite(drop) or not 0<=drop<=100 or growth<0:
        raise ValueError("Invalid regression budget")
    base, now = read_report(before), read_report(after)
    failures = []
    for name in sorted(base.keys() | now.keys()):
        if name not in base or name not in now or base[name][0]!=now[name][0]:
            failures.append(f"{name} interface, signal widths or reset schedule changed")
            continue
        _, rate, stall, events, unknown, kinds, pending = now[name]
        _, old_rate, old_stall, old_events, old_unknown, old_kinds, old_pending = base[name]
        print(f"{name} utilization {old_rate:.2f}% → {rate:.2f}% | peak stall "
              f"{old_stall} → {stall} | findings {old_events} → {events}")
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
