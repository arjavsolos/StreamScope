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
