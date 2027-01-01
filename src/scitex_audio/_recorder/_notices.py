"""Scheduling and batching decisions for recorder notices."""

from collections.abc import Iterable, Set
from datetime import datetime, timedelta, tzinfo


def overnight_release_at(timestamp_ns: int, timezone: tzinfo) -> datetime | None:
    """Return 07:00 local time for notices recorded during the overnight batch."""
    local = datetime.fromtimestamp(timestamp_ns // 10**9, timezone)
    if 7 <= local.hour < 23:
        return None
    if local.hour >= 23:
        local += timedelta(days=1)
    return local.replace(hour=7, minute=0, second=0, microsecond=0)


def intake_notice_groups(
    records: Iterable[tuple[int, object, float | None]],
    reported: Set[int],
    cutoff: int,
    now: float,
    timezone: tzinfo,
) -> dict[datetime | None, list[tuple[int, float]]]:
    """Group unreported recordings by release time, keeping input order within each batch."""
    groups: dict[datetime | None, list[tuple[int, float]]] = {}
    for number, _, duration in records:
        if number <= cutoff or number in reported or duration is None:
            continue
        release_at = overnight_release_at(number, timezone)
        if release_at is None or release_at.timestamp() <= now:
            groups.setdefault(release_at, []).append((number, duration))
    return groups
