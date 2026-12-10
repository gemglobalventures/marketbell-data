"""python -m marketbell_data [--out dist/sessions.json] [--today YYYY-MM-DD]"""

import argparse
import datetime as dt
from pathlib import Path

from .build import build, write
from .events import build_events

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    p = argparse.ArgumentParser(description="Build sessions.json from exchanges/, and events.json beside it from events/")
    p.add_argument("--out", type=Path, default=ROOT / "dist" / "sessions.json")
    p.add_argument("--today", type=dt.date.fromisoformat, default=dt.date.today())
    args = p.parse_args()
    doc = build(ROOT / "exchanges", args.today)
    write(doc, args.out)
    n = sum(len(e["intervals"]) for e in doc["exchanges"])
    until = dt.datetime.fromtimestamp(doc["valid_until"], dt.timezone.utc).date()
    print(f"Wrote {args.out}: {len(doc['exchanges'])} exchanges, {n} intervals, valid until {until}")
    events = build_events(ROOT / "events", args.today)
    write(events, args.out.with_name("events.json"))
    print(f"Wrote {args.out.with_name('events.json')}: {len(events['events'])} events")


if __name__ == "__main__":
    main()
