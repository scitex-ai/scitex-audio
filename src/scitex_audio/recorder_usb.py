"""Track recorder connections across polls without repeating short reconnects."""

from collections.abc import Mapping, Set


def track_connections(
    absent_since: Mapping[str, int | None],
    present: Set[str],
    *,
    now_ns: int,
    now_s: int,
    initialized: bool,
    reconnect_seconds: int = 600,
) -> tuple[dict[str, int | None], list[int]]:
    """Return updated absence timestamps and new connection event numbers.

    A successful initial poll establishes a baseline. Subsequent polls report
    new devices and reconnections after more than `reconnect_seconds`. Skip
    this function when a poll cannot determine which devices are connected.
    """
    updated = {
        device: now_s if previous is None and device not in present else previous
        for device, previous in absent_since.items()
    }
    events = []
    for index, device in enumerate(sorted(present)):
        previous = absent_since.get(device)
        is_new = device not in absent_since
        is_reconnect = previous is not None and now_s - previous > reconnect_seconds
        if initialized and (is_new or is_reconnect):
            events.append(now_ns + index)
        updated[device] = None
    return updated, events
