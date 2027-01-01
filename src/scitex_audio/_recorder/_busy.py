"""Read-only recorder status decisions for the lock and device probes."""

IDLE = 0
BUSY = 1
UNKNOWN = 2


def volume_status(result: tuple[int, bytes]) -> int:
    """Interpret the return code and response of the device probe."""
    code, value = result
    if code != 0:
        return UNKNOWN
    return {b"attached": BUSY, b"absent": IDLE}.get(value, UNKNOWN)


def combined(lock: int, volume: int) -> int:
    """Report busy on either positive probe, and idle only on two negatives."""
    if BUSY in (lock, volume):
        return BUSY
    return IDLE if lock == volume == IDLE else UNKNOWN
