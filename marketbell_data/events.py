"""Turns events/*.yaml into events.json: economic releases and rate decisions, in UTC.

Like sessions.json, the app reads only the result and does no calendar work of its own.
"""

from __future__ import annotations

import datetime as dt
import re
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

SCHEMA = 1
KINDS = ("fomc", "cpi", "nfp", "pce", "gdp")
STATUSES = ("scheduled", "tentative", "moved")
LOOKBACK_DAYS = 2


class EventError(ValueError):
    pass


class _StrictLoader(yaml.SafeLoader):
    """YAML lets a later key quietly replace an earlier one; here that loses a release."""


def _mapping(loader: _StrictLoader, node: yaml.MappingNode) -> dict:
    keys = [loader.construct_object(k) for k, _ in node.value]
    for k in keys:
        if keys.count(k) > 1:
            raise EventError(f"{k} is given twice (line {node.start_mark.line + 1})")
    return loader.construct_mapping(node, deep=True)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _period(key: str, kind: str, where: str) -> str:
    """"2026-12" is "December 2026"; "2026-q4-advance" is "Q4 2026, advance estimate"."""
    if m := re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", key):
        month = dt.date(int(m[1]), int(m[2]), 1).strftime("%B %Y")
        return f"{month} meeting" if kind == "fomc" else month
    if m := re.fullmatch(r"(\d{4})-q([1-4])-(advance|second|third)", key):
        return f"Q{m[2]} {m[1]}, {m[3]} estimate"
    raise EventError(f"{where}: {key!r} is not a period like 2026-12 or 2026-q4-advance")


def _earliest(key: str, kind: str) -> dt.date:
    """The first day an event for this period could be: a release follows the period."""
    year, rest = int(key[:4]), key[5:]
    month = int(rest[1]) * 3 if rest.startswith("q") else int(rest)
    if kind == "fomc":
        return dt.date(year, month, 1)
    return dt.date(year + month // 12, month % 12 + 1, 1)


def load_events(path: Path) -> tuple[list[dict], int]:
    """The file's events, and the moment its coverage ends."""
    raw = yaml.load(path.read_text(), _StrictLoader)
    try:
        tz = ZoneInfo(raw["timezone"])
        region, through = raw["region"], raw["covered_through"]
        out = []
        for kind, r in raw["releases"].items():
            if kind not in KINDS:
                raise EventError(f"{path.name}: kind {kind!r} is not one of {KINDS}")
            for key, value in r["dates"].items():
                where = f"{path.name}: {kind} {key}"
                entry = value if isinstance(value, dict) else {"date": value}
                day = entry["date"]
                if not isinstance(day, dt.date):
                    raise EventError(f"{where}: {day!r} is not a date like 2027-01-13")
                if day.weekday() > 4 or day > through:
                    raise EventError(f"{where}: {day} is a weekend or after covered_through")
                period = _period(str(key), kind, where)
                if day < _earliest(str(key), kind):
                    raise EventError(f"{where}: {day} is before the period it reports on is over")
                status = entry.get("status", r.get("status", "scheduled"))
                if status not in STATUSES:
                    raise EventError(f"{where}: status {status!r} is not one of {STATUSES}")
                try:
                    at = dt.time.fromisoformat(str(entry.get("time", r["time"])))
                except ValueError as e:
                    raise EventError(f"{where}: {e}") from e
                out.append({
                    "id": f"{region.lower()}-{kind}-{key}",
                    "kind": kind,
                    "region": region,
                    "short": r["short"],
                    "name": r["name"],
                    "period": period,
                    "at": int(dt.datetime.combine(day, at, tzinfo=tz).timestamp()),
                    "status": status,
                })
    except KeyError as e:
        raise EventError(f"{path.name}: missing {e.args[0]}") from e
    end = dt.datetime.combine(through + dt.timedelta(days=1), dt.time(0), tzinfo=tz)
    return out, int(end.timestamp())


def build_events(directory: Path, today: dt.date) -> dict:
    loaded = [load_events(p) for p in sorted(directory.glob("*.yaml"))]
    events = sorted((e for found, _ in loaded for e in found), key=lambda e: (e["at"], e["id"]))
    seen: set[str] = set()
    for e in events:
        if e["id"] in seen:
            raise EventError(f"{e['id']} is given twice")
        seen.add(e["id"])
    first = dt.datetime.combine(today - dt.timedelta(days=LOOKBACK_DAYS), dt.time(0), dt.timezone.utc).timestamp()
    return {
        "schema": SCHEMA,
        "generated_at": int(time.time()),
        "valid_until": max(end for _, end in loaded),
        "events": [e for e in events if e["at"] >= first],
    }


def running_out(directory: Path, today: dt.date, days: int = 45) -> list[str]:
    """The kinds with no date `days` days from now or later: time to add next year's."""
    limit = dt.datetime.combine(today + dt.timedelta(days=days), dt.time(0), dt.timezone.utc).timestamp()
    last: dict[str, int] = {}
    for p in directory.glob("*.yaml"):
        for e in load_events(p)[0]:
            last[e["kind"]] = max(last.get(e["kind"], 0), e["at"])
    return sorted(k for k in KINDS if last.get(k, 0) < limit)


if __name__ == "__main__":
    # The weekly check: fails, so that GitHub writes to the owner, when dates run short.
    short = running_out(Path(__file__).resolve().parent.parent / "events", dt.date.today())
    if short:
        raise SystemExit(f"events/ needs more dates for: {', '.join(short)}")
    print("Every kind has dates more than 45 days ahead")
