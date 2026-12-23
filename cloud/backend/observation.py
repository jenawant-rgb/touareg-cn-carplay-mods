"""Read-only analysis of a manually timed parking interval."""

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

DAY = 86400
SIGNALS = ("doorsOpen", "windowsOpen", "roofOpen", "trunkOpen", "locked", "fuelPct")


class ParkingInterval(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    stopped: int
    locked: int
    end: int


def analyze(conn, table, interval, now):
    start, lock, end = interval.stopped, interval.locked, interval.end
    if not (now - 30 * DAY <= start <= lock < end <= now and end - start <= DAY):
        raise HTTPException(422, "Invalid parking interval")

    # Ingest accepts uploads delayed by up to a day or ahead by at most 5 s.
    # Count late deliveries separately even when their captures precede ignition off.
    c = table.c
    query = (
        select(c.captured, c.received, c.data)
        .where(
            c.captured >= start - DAY,
            c.captured <= end + 5,
            (c.captured >= start) | (c.received > lock),
        )
        .order_by(c.captured)
        .execution_options(yield_per=256)
    )
    before_lock = received = delayed = after_end = captures = ambiguous = 0
    first = last = previous = None
    longest_gap = 0
    seen = dict.fromkeys(SIGNALS, 0)
    comparisons = dict.fromkeys(SIGNALS, 0)
    changed = dict.fromkeys(SIGNALS, 0)
    for t, arrival, data in conn.execute(query):
        if lock < arrival <= end:
            received += 1
            if t <= lock:
                delayed += 1
        if start <= t < lock:
            before_lock += 1
        if t == lock:
            ambiguous += 1
        if not lock < t <= end:
            continue
        captures += 1
        if arrival > end:
            after_end += 1
        if first is None:
            first = t
        gap = t - last if last is not None else 0
        longest_gap = max(longest_gap, gap)
        for key in SIGNALS:
            value = data.get(key)
            if value is None:
                continue
            seen[key] += 1
            if previous is not None and gap <= 90 and previous.get(key) is not None:
                comparisons[key] += 1
                changed[key] += int(previous[key] != value)
        previous, last = data, t

    return dict(
        beforeLock=before_lock,
        sameSecond=ambiguous,
        captured=captures,
        received=received,
        preLockDelivered=delayed,
        deliveredAfterEnd=after_end,
        first=first,
        last=last,
        maxGap=longest_gap if captures >= 2 else None,
        valid=seen,
        comparisons=comparisons,
        changes=changed,
    )
