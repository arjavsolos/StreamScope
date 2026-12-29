"""Explain observed differences separately from suggested RTL checks."""


def explain(issue):
    reason = issue["reason"]
    a, b = issue.get("expected"), issue.get("actual")
    if "output_keep" in issue:
        where = f"Packet {issue['packet']}, byte offset {issue['byte_offset']}."
        if b == "TLAST":
            return (f"{where} The output packet ended before the expected byte. "
                    f"Output TKEEP was {issue['output_keep']:#x}. Check the final lane mask and TLAST timing.")
        if a == "TLAST":
            return f"{where} Expected a packet boundary here. Check for extra enabled lanes or late TLAST."
        return f"{where} Expected {a}, received {b}. Check byte ordering and the selected transformation."
    if "depth exceeded" in reason.lower():
        return "The comparison queue filled. Increase --depth and check whether the output is draining."
    if "Unknown" in reason:
        return "The comparison lost alignment. Check reset and unknown signals before this edge."
    if "no observed input" in reason or "without corresponding input" in reason:
        return "Check for data already buffered when capture started and verify the selected source."
    if reason == "latency exceeded":
        return (f"The transfer took {b['edge'] - a['edge']} cycles. "
                f"Output wait was {b['wait']} cycles. Inspect downstream READY and internal buffering.")
    if reason == "output precedes input":
        return "Check stage order, clock selection and whether capture started with data in flight."
    if reason == "unmatched input at capture end":
        return "Extend capture through pipeline drain before treating the missing output as loss."
    alignment = issue.get("alignment")
    if alignment and alignment["kind"] == "ambiguous":
        return "Multiple explanations fit the observed transfers. Check repeated values and capture more context."
    if alignment and "swap" not in issue:
        size = alignment["size"]
        action = {"loss": "missing input", "duplication": "repeated output",
                  "insertion": "extra output", "reorder": "reordered"}[alignment["kind"]]
        unit = "beat" if size == 1 else "beats"
        hint = (f"Possible {action} span of {size} {unit}. "
                f"Input beat {alignment['input_beat']} and output beat {alignment['output_beat']} "
                f"start a run of {alignment['matched']} matching transfers.")
        if "next_difference" in alignment:
            later = alignment["next_difference"]
            hint += (f" Check input beat {later['expected']['beat']} and output beat "
                     f"{later['actual']['beat']} for the next difference.")
        return hint
    if reason == "possible adjacent swap":
        swap = issue["swap"]
        return (f"Input beats {a['beat']} and {swap['second_input']['beat']} appear in reverse "
                f"order at output edges {b['edge']} and {swap['second_output']['edge']}. "
                f"Following matches checked: {swap['following_matches']}. "
                "Inspect FIFO read order and arbitration under backpressure.")
    if reason.startswith("possible") or reason in ("extra output", "ambiguous shift"):
        return "Compare neighboring handshakes and FIFO pointer enables. Repeated values can obscure alignment."
    if isinstance(a, dict) and isinstance(b, dict):
        prefix = "t" if "tkeep" in a else ""
        for field, hint in (
            ("keep", "Check byte enables and KEEP configuration. Masked bytes cannot establish payload corruption."),
            ("strb", "Check which enabled lanes carry data versus position bytes."),
            ("last", "Check the packet counter and whether it advances only on accepted beats."),
            ("data", "Check alignment first, then inspect the data register and FIFO read enable."),
            ("id", "Verify stream routing and ID propagation."),
            ("dest", "Check destination selection and routing."),
            ("user", "Check metadata propagation alongside the payload."),
        ):
            key = prefix + field if field != "id" else "tid"
            if a.get(key) != b.get(key):
                def display(value):
                    return hex(value) if isinstance(value, int) else str(value)
                return (f"T{field.upper()} differs. Expected {display(a.get(key))}, "
                        f"observed {display(b.get(key))}. {hint}")
    return "Review the source and output handshakes around the first failing edge."


def explain_stream(kind, row, stalled, changed=()):
    """Keep sampled handshake evidence separate from possible RTL causes."""
    edge = row["edge"]
    if kind in ("withdrawn", "payload", "control"):
        evidence = f"Backpressure began at edge {edge-stalled}. "
        if kind == "withdrawn":
            evidence += f"VALID fell at edge {edge} before the beat was accepted."
            rule = "Once the source asserts VALID, it must keep VALID high until a handshake."
            check = "Inspect the source VALID clear condition and any flush or pause input during the stall."
        else:
            if row["tready"] is None:
                evidence += f"READY was unknown at edge {edge}. Acceptance is uncertain."
            elif row["tready"]:
                evidence += f"VALID and READY were both high at edge {edge}. The changed beat was accepted."
            else:
                evidence += f"READY was still low at edge {edge}. No transfer occurred."
            if kind == "payload":
                rule = "Enabled data bytes must stay stable through the accepting edge."
                check = ("Check the source payload register enable and FIFO read pointer. "
                         "Look for an overwrite while VALID was high and READY was low.")
            else:
                rule = "Sideband signals must remain paired with the pending beat through acceptance."
                checks = []
                if "tlast" in changed:
                    checks.append("Check whether the packet counter or TLAST generator advanced during the stall.")
                if {"tkeep", "tstrb"}.intersection(changed):
                    checks.append("Compare the byte mask register enable with the data register enable.")
                if set(changed).difference(("tlast", "tkeep", "tstrb")) or not checks:
                    checks.append("Inspect the sideband registers and source selection logic during the stall.")
                check = " ".join(checks)
        return dict(category="Protocol violation", evidence=evidence, rule=rule, check=check)

    category, rule, check = {
        "qualifier": ("Protocol violation",
                      "A lane with TKEEP low cannot have TSTRB high.",
                      "Check the final byte mask and how TSTRB is generated for partial beats."),
        "stall": ("Configured stall limit",
                  "Backpressure is legal. The observed wait reached the configured limit.",
                  "Check downstream FIFO capacity and the conditions that drive READY low."),
        "packet": ("Configured packet length",
                   "The accepted beat disagrees with the configured packet length. AXI streams can have variable lengths.",
                   "Verify the expected length, then check the accepted-beat counter driving TLAST."),
        "unknown": ("Incomplete evidence",
                    "An unknown sample interrupted checking. This alone cannot establish a protocol violation.",
                    "Check reset, waveform visibility and uninitialized drivers at this edge.")
    }[kind]
    return dict(category=category, evidence="", rule=rule, check=check)
