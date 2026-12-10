"""Loads and checks the exchange files in exchanges/*.yaml.

Each file describes one exchange: its time zone, the sessions of a normal trading day
in local time, and the days that differ from normal (holidays, and special days such as
early closes, whose sessions replace the normal ones). See README.md for the format.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

KINDS = ("overnight", "pre", "regular", "break", "post")
# A session marked so starts on the evening before the trading day it belongs to, as an
# overnight session does: Monday's 21:00-04:00 session starts on Sunday at 21:00.
PREVIOUS_DAY = "previous_day"
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class Session:
    kind: str
    start: dt.time
    end: dt.time
    starts_previous_day: bool = False

    @property
    def start_minute(self) -> int:
        """Minutes from the trading day's midnight; negative if it starts the day before."""
        m = self.start.hour * 60 + self.start.minute
        return m - 1440 if self.starts_previous_day else m

    @property
    def end_minute(self) -> int:
        return self.end.hour * 60 + self.end.minute


@dataclass(frozen=True)
class SpecialDay:
    name: str
    sessions: tuple[Session, ...]


@dataclass
class Exchange:
    id: str
    name: str
    short: str
    timezone: str
    covered_through: dt.date
    trading_days: frozenset[int]  # 0 = Monday
    sessions: tuple[Session, ...]
    holidays: dict[dt.date, str] = field(default_factory=dict)
    special_days: dict[dt.date, SpecialDay] = field(default_factory=dict)
    calendar: str | None = None  # exchange_calendars code, for the cross-check
    sources: dict[str, str] = field(default_factory=dict)
    verified: dict[int, bool] = field(default_factory=dict)

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def sessions_on(self, day: dt.date) -> tuple[Session, ...]:
        """The sessions held on `day`, in local time; empty when the exchange is shut."""
        if day in self.holidays:
            return ()
        if day in self.special_days:
            return self.special_days[day].sessions
        if day.weekday() not in self.trading_days:
            return ()
        return self.sessions


class ExchangeError(ValueError):
    pass


def _time(value: str, where: str) -> dt.time:
    try:
        return dt.time.fromisoformat(str(value))
    except ValueError as e:
        raise ExchangeError(f"{where}: {value!r} is not a time like 09:30") from e


def _sessions(raw, where: str) -> tuple[Session, ...]:
    out = []
    for i, item in enumerate(raw or []):
        if not (isinstance(item, list) and len(item) in (3, 4)):
            raise ExchangeError(f"{where}[{i}]: expected [kind, start, end] or [kind, start, end, {PREVIOUS_DAY}]")
        kind, start, end, *flag = item
        if kind not in KINDS:
            raise ExchangeError(f"{where}[{i}]: kind {kind!r} is not one of {KINDS}")
        if flag and flag != [PREVIOUS_DAY]:
            raise ExchangeError(f"{where}[{i}]: the fourth item can only be {PREVIOUS_DAY}")
        s = Session(kind, _time(start, where), _time(end, where), starts_previous_day=bool(flag))
        if s.start_minute >= s.end_minute:
            raise ExchangeError(f"{where}[{i}]: starts at or after it ends")
        out.append(s)
    for a, b in zip(out, out[1:]):
        if b.start_minute < a.end_minute:
            raise ExchangeError(f"{where}: {a.kind} and {b.kind} overlap or are out of order")
    if out and not any(s.kind == "regular" for s in out):
        raise ExchangeError(f"{where}: a trading day needs at least one regular session")
    return tuple(out)


def _date(value, where: str) -> dt.date:
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError as e:
        raise ExchangeError(f"{where}: {value!r} is not a date like 2026-12-25") from e


def load(path: Path) -> Exchange:
    raw = yaml.safe_load(path.read_text())
    where = path.name
    try:
        days = raw["trading_days"]
        bad = [d for d in days if d not in WEEKDAYS]
        if bad:
            raise ExchangeError(f"{where}: unknown trading days {bad}")
        ex = Exchange(
            id=raw["id"],
            name=raw["name"],
            short=raw["short"],
            timezone=raw["timezone"],
            covered_through=_date(raw["covered_through"], f"{where}: covered_through"),
            trading_days=frozenset(WEEKDAYS.index(d) for d in days),
            sessions=_sessions(raw["sessions"], f"{where}: sessions"),
            holidays={
                _date(d, f"{where}: holidays"): str(n) for d, n in (raw.get("holidays") or {}).items()
            },
            special_days={
                _date(d, f"{where}: special_days"): SpecialDay(
                    name=str(v["name"]),
                    sessions=_sessions(v["sessions"], f"{where}: special_days {d}"),
                )
                for d, v in (raw.get("special_days") or {}).items()
            },
            calendar=raw.get("calendar"),
            sources=raw.get("sources") or {},
            verified={int(k): bool(v) for k, v in (raw.get("verified") or {}).items()},
        )
    except KeyError as e:
        raise ExchangeError(f"{where}: missing {e.args[0]}") from e

    if ex.id != path.stem:
        raise ExchangeError(f"{where}: id {ex.id!r} must match the file name")
    ZoneInfo(ex.timezone)  # raises for an unknown zone
    for d in ex.holidays:
        if d in ex.special_days:
            raise ExchangeError(f"{where}: {d} is both a holiday and a special day")
        if d.weekday() not in ex.trading_days:
            raise ExchangeError(f"{where}: holiday {d} falls on a day the exchange never trades")
    for d in [*ex.holidays, *ex.special_days]:
        if d > ex.covered_through:
            raise ExchangeError(f"{where}: {d} is after covered_through {ex.covered_through}")
    return ex


def load_all(folder: Path) -> list[Exchange]:
    return [load(p) for p in sorted(folder.glob("*.yaml"))]
