def parse_guest_count(value: object) -> int:
    """Validate the occupancy supported by the direct booking flow."""
    count = str(value).strip()
    if count not in {"1", "2"}:
        raise ValueError("Das Gartenzimmer ist für 1 oder 2 Gäste buchbar.")
    return int(count)
