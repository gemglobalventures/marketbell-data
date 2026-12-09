"""Writes a first draft of an exchange file from the exchange_calendars library.

A draft, not the truth: the library can be wrong or behind, and it knows only regular
hours and breaks (not pre- or post-market). Check each year against the exchange's own
calendar, add extended hours by hand, then set `verified` for that year.

    python -m marketbell_data.seed XNYS 2026 2027 > exchanges/XNYS.yaml
"""

from __future__ import annotations

import ast
import datetime as dt
import sys

import exchange_calendars as xc
import pandas as pd


def _hhmm(ts: pd.Timestamp, tz: str) -> str:
    return ts.tz_convert(tz).strftime("%H:%M")


def _day_sessions(row, tz: str) -> list[list[str]]:
    o, c = _hhmm(row["open"], tz), _hhmm(row["close"], tz)
    if pd.isna(row["break_start"]):
        return [["regular", o, c]]
    bs, be = _hhmm(row["break_start"], tz), _hhmm(row["break_end"], tz)
    return [["regular", o, bs], ["break", bs, be], ["regular", be, c]]


def seed(code: str, first_year: int, last_year: int) -> str:
    start, end = f"{first_year}-01-01", f"{last_year}-12-31"
    try:
        cal = xc.get_calendar(code, start=start, end=end)
        last_day = dt.date(last_year, 12, 31)
    except ValueError:
        # The library's holidays stop earlier: cover only what it has.
        cal = xc.get_calendar(code, start=start)
        last_day = cal.last_session.date()
    tz = str(cal.tz)
    sched = cal.schedule

    # The normal day: the most common shape of session.
    shapes = sched.apply(lambda r: repr(_day_sessions(r, tz)), axis=1)
    normal = ast.literal_eval(shapes.mode()[0])
    weekmask = getattr(cal, "weekmask", "1111100")
    days = [d for d, on in zip(["mon", "tue", "wed", "thu", "fri", "sat", "sun"], weekmask) if on == "1"]

    names: dict[dt.date, str] = {}
    if cal.regular_holidays is not None:
        named = cal.regular_holidays.holidays(pd.Timestamp(start), pd.Timestamp(end), return_name=True)
        names = {d.date(): n for d, n in named.items()}

    sessions = {d.date() for d in sched.index}
    holidays = {}
    d = dt.date(first_year, 1, 1)
    while d <= last_day:
        if d.weekday() in [i for i, on in enumerate(weekmask) if on == "1"] and d not in sessions:
            holidays[d] = names.get(d, "Exchange holiday")
        d += dt.timedelta(days=1)

    special = {
        idx.date(): _day_sessions(row, tz)
        for idx, row in sched.iterrows()
        if _day_sessions(row, tz) != normal
    }

    q = lambda s: '"' + s.replace('"', "'") + '"'  # noqa: E731
    lines = [
        f"id: {code}",
        f"name: {code}",
        f"short: {code}",
        f"timezone: {tz}",
        f"calendar: {code}",
        f"covered_through: {last_day.isoformat()}",
        f"trading_days: [{', '.join(days)}]",
        "sessions:",
        *[f"  - [{k}, \"{a}\", \"{b}\"]" for k, a, b in normal],
        "holidays:",
        *[f"  {d.isoformat()}: {q(n)}" for d, n in sorted(holidays.items())],
        "special_days:",
    ]
    for day, sess in sorted(special.items()):
        lines += [f"  {day.isoformat()}:", '    name: "Shortened day"', "    sessions:"]
        lines += [f"      - [{k}, \"{a}\", \"{b}\"]" for k, a, b in sess]
    lines += ["sources:", "  calendar: ", "verified:"]
    lines += [f"  {y}: false" for y in range(first_year, last_day.year + 1)]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    code, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    sys.stdout.write(seed(code, a, b))
