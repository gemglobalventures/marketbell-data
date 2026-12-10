"""Turns the exchange files into sessions.json: every session as a UTC interval.

The app reads only this file and does no calendar work of its own, so daylight saving,
lunch breaks and early closes are all settled here, where the tests can check them.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .exchanges import Exchange, load_all

SCHEMA = 1
HORIZON_DAYS = 548  # about 18 months
LOOKBACK_DAYS = 2  # so an app that has just fetched can still place "now" at a day's edge


def _epoch(day: dt.date, t: dt.time, ex: Exchange) -> int:
    return int(dt.datetime.combine(day, t, tzinfo=ex.tz).timestamp())


def _end_of_day(day: dt.date, ex: Exchange) -> int:
    return _epoch(day + dt.timedelta(days=1), dt.time(0, 0), ex)


def build_exchange(ex: Exchange, start: dt.date, end: dt.date) -> dict:
    """Intervals and events for days start..end inclusive, in the exchange's own calendar."""
    last = min(end, ex.covered_through)
    intervals: list[list] = []
    events: list[dict] = []
    day = start
    while day <= last:
        for s in ex.sessions_on(day):
            start_day = day - dt.timedelta(days=1) if s.starts_previous_day else day
            intervals.append([_epoch(start_day, s.start, ex), _epoch(day, s.end, ex), s.kind])
        if day in ex.holidays:
            events.append({"date": day.isoformat(), "kind": "holiday", "name": ex.holidays[day]})
        elif day in ex.special_days:
            sp = ex.special_days[day]
            regular = [s for s in sp.sessions if s.kind == "regular"]
            events.append(
                {
                    "date": day.isoformat(),
                    "kind": "special",
                    "name": sp.name,
                    "regular_open": regular[0].start.strftime("%H:%M"),
                    "regular_close": regular[-1].end.strftime("%H:%M"),
                }
            )
        day += dt.timedelta(days=1)

    for a, b in zip(intervals, intervals[1:]):
        if b[0] < a[1]:
            raise ValueError(f"{ex.id}: intervals overlap at {a} and {b}")

    return {
        "id": ex.id,
        "name": ex.name,
        "short": ex.short,
        "timezone": ex.timezone,
        "valid_until": _end_of_day(last, ex),
        "verified_years": sorted(y for y, ok in ex.verified.items() if ok),
        "intervals": intervals,
        "events": events,
    }


def build(folder: Path, today: dt.date, now: dt.datetime | None = None) -> dict:
    exchanges = load_all(folder)
    if not exchanges:
        raise ValueError(f"no exchange files in {folder}")
    start = today - dt.timedelta(days=LOOKBACK_DAYS)
    end = today + dt.timedelta(days=HORIZON_DAYS)
    built = [build_exchange(ex, start, end) for ex in exchanges]
    now = now or dt.datetime.now(dt.timezone.utc)
    return {
        "schema": SCHEMA,
        "generated_at": int(now.timestamp()),
        "valid_from": int(dt.datetime.combine(start, dt.time(0), tzinfo=dt.timezone.utc).timestamp()),
        # Each exchange has its own valid_until; this one is the latest of them, the
        # point past which the file says nothing at all.
        "valid_until": max(e["valid_until"] for e in built),
        "exchanges": built,
    }


def write(doc: dict, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    # Compact: intervals are most of the file and need no indenting to be read.
    out.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n")
