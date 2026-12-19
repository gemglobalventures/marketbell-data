"""python -m marketbell_data.coverage: fails when an exchange's days are about to end.

After covered_through an exchange has no hours, so next year's days have to be added before.
Run once a week, apart from publishing: short coverage must not stop a correction.
"""

import datetime as dt
from pathlib import Path

from .exchanges import load_all

WARN_DAYS = 90


def running_out(directory: Path, today: dt.date, days: int = WARN_DAYS) -> list[str]:
    """The exchanges whose last covered day is less than `days` away."""
    limit = today + dt.timedelta(days=days)
    return [f"{e.id} (ends {e.covered_through})" for e in load_all(directory) if e.covered_through < limit]


if __name__ == "__main__":
    short = running_out(Path(__file__).resolve().parent.parent / "exchanges", dt.date.today())
    if short:
        raise SystemExit(f"exchanges/ needs next year's days for: {', '.join(short)}")
    print(f"Every exchange has its days for the next {WARN_DAYS} days or more")
