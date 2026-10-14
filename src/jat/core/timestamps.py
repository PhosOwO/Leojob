from __future__ import annotations

from datetime import datetime, timezone


def normalize_timestamp(value: object) -> str | None:
    """Normalize common epoch timestamps while preserving textual site dates."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if number >= 1_000_000_000_000:
            number /= 1000
        if 946_684_800 <= number <= 4_102_444_800:
            return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()
        return None

    text = str(value).strip()
    if not text:
        return None
    if text.isdigit() and len(text) in {10, 13}:
        number = int(text)
        if len(text) == 13:
            number /= 1000
        if 946_684_800 <= number <= 4_102_444_800:
            return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()
        return None
    return text
