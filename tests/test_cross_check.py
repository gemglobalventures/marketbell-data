"""Our exchange files against the exchange_calendars library, day by day.

Two sources kept apart, so that a slip in either one shows up here. When they disagree,
check the exchange's own calendar (sources.calendar in the file) and fix whichever is
wrong; if the library is the one that is wrong, list the day in LIBRARY_WRONG with why.
Only regular sessions and breaks are compared: the library knows nothing of pre- and
post-market.
"""

import datetime as dt
from pathlib import Path

import pandas as pd
import pytest

xc = pytest.importorskip("exchange_calendars")

from marketbell_data.build import build_exchange  # noqa: E402
from marketbell_data.exchanges import load_all  # noqa: E402

EXCHANGES = Path(__file__).resolve().parent.parent / "exchanges"

# (exchange id, date): reason the library is wrong for that day.
_SGX_HALF_DAY = "SGX trades 09:00-12:00 on this eve; the library has a full day"
LIBRARY_WRONG: dict[tuple[str, str], str] = {
    ("XSES", "2026-02-16"): _SGX_HALF_DAY,
    ("XSES", "2026-12-24"): _SGX_HALF_DAY,
    ("XSES", "2026-12-31"): _SGX_HALF_DAY,
    # The library has no 2027 for SGX yet; listed so that the release that adds it passes.
    ("XSES", "2027-02-05"): _SGX_HALF_DAY,
    ("XSES", "2027-12-24"): _SGX_HALF_DAY,
    ("XSES", "2027-12-31"): _SGX_HALF_DAY,
}


# Exchanges whose lunch break the library leaves out on every day: our day is compared
# with the break filled in.
LIBRARY_HAS_NO_BREAK = {
    "XSES": "SGX breaks 12:00-13:00 (Regulatory Notice 8.2.1); the library trades straight through",
}


def ours(ex, start, end) -> dict[dt.date, list[tuple[int, int, str]]]:
    by_day: dict[dt.date, list] = {}
    for a, b, kind in build_exchange(ex, start, end)["intervals"]:
        if kind in ("regular", "break"):
            d = dt.datetime.fromtimestamp(a, ex.tz).date()
            by_day.setdefault(d, []).append((a, b, kind))
    if ex.id in LIBRARY_HAS_NO_BREAK:
        by_day = {d: [(ivs[0][0], ivs[-1][1], "regular")] for d, ivs in by_day.items()}
    return by_day


def theirs(cal, start, end) -> dict[dt.date, list[tuple[int, int, str]]]:
    out = {}
    for idx, row in cal.schedule.loc[pd.Timestamp(start) : pd.Timestamp(end)].iterrows():
        o, c = int(row["open"].timestamp()), int(row["close"].timestamp())
        if pd.isna(row["break_start"]):
            out[idx.date()] = [(o, c, "regular")]
        else:
            bs, be = int(row["break_start"].timestamp()), int(row["break_end"].timestamp())
            out[idx.date()] = [(o, bs, "regular"), (bs, be, "break"), (be, c, "regular")]
    return out


@pytest.mark.parametrize("ex", [e for e in load_all(EXCHANGES) if e.calendar], ids=lambda e: e.id)
def test_matches_exchange_calendars(ex):
    start = min([*ex.holidays, *ex.special_days], default=dt.date.today())
    start = dt.date(start.year, 1, 1)
    try:
        cal = xc.get_calendar(ex.calendar, start=start.isoformat(), end=ex.covered_through.isoformat())
        end = ex.covered_through
    except ValueError:
        cal = xc.get_calendar(ex.calendar, start=start.isoformat())
        end = min(ex.covered_through, cal.last_session.date())

    a, b = ours(ex, start, end), theirs(cal, start, end)
    diffs = []
    for d in sorted(set(a) | set(b)):
        if a.get(d) != b.get(d) and (ex.id, d.isoformat()) not in LIBRARY_WRONG:
            diffs.append(f"{d}: ours {a.get(d)} library {b.get(d)}")
    assert not diffs, f"{ex.id} differs from exchange_calendars on {len(diffs)} days:\n" + "\n".join(diffs[:20])
