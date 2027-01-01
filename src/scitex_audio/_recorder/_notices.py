"""Scheduling decisions for recorder notices."""

from datetime import datetime, timedelta, tzinfo


def overnight_release_at(timestamp_ns: int, timezone: tzinfo) -> datetime | None:
    """Return 07:00 local time for notices recorded during the overnight batch."""
    local = datetime.fromtimestamp(timestamp_ns // 10**9, timezone)
    if 7 <= local.hour < 23:
        return None
    if local.hour >= 23:
        local += timedelta(days=1)
    return local.replace(hour=7, minute=0, second=0, microsecond=0)
