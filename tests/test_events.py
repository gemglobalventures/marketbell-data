import datetime as dt
from collections import Counter
from pathlib import Path

import pytest

from marketbell_data.events import EventError, build_events, load_events, running_out

# The dates as first published. The tests of what they turn into use this copy: a test that
# pinned the real file would stop a correction from being published on the day it is needed.
EVENTS = Path(__file__).resolve().parent / "fixtures" / "events"
REAL = Path(__file__).resolve().parent.parent / "events"
UTC = dt.timezone.utc


def utc(s: str) -> int:
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp())


def doc(directory=EVENTS):
    return build_events(directory, dt.date(2026, 12, 10))


def by_id(event_id: str) -> dict:
    return next(e for e in doc()["events"] if e["id"] == event_id)


def test_2027_is_complete():
    n = Counter(e["kind"] for e in doc()["events"] if utc("2027-01-01T05:00") <= e["at"])
    assert n == {"cpi": 12, "nfp": 12, "pce": 12, "gdp": 12, "fomc": 7}


def test_the_october_strategy_meeting_is_not_a_rate_decision():
    assert not [e for e in doc()["events"] if e["id"] == "us-fomc-2027-10"]


@pytest.mark.parametrize("directory", [EVENTS, REAL])
def test_sorted_unique_and_on_weekdays(directory):
    events = doc(directory)["events"]
    assert [e["at"] for e in events] == sorted(e["at"] for e in events)
    assert len({e["id"] for e in events}) == len(events)
    assert all(dt.datetime.fromtimestamp(e["at"], UTC).weekday() < 5 for e in events)


def test_new_york_times_follow_daylight_saving():
    assert by_id("us-cpi-2026-12")["at"] == utc("2027-01-13T13:30")
    assert by_id("us-cpi-2027-06")["at"] == utc("2027-07-14T12:30")
    assert by_id("us-fomc-2027-03")["at"] == utc("2027-03-17T18:00")


def test_an_entry_says_what_it_is():
    assert by_id("us-cpi-2026-12") == {
        "id": "us-cpi-2026-12", "kind": "cpi", "region": "US", "short": "CPI",
        "name": "Consumer Price Index", "period": "December 2026",
        "at": utc("2027-01-13T13:30"), "status": "scheduled",
    }
    assert by_id("us-gdp-2026-q4-advance")["period"] == "Q4 2026, advance estimate"
    assert by_id("us-fomc-2027-01")["status"] == "tentative"


SMALL = """
region: US
timezone: America/New_York
covered_through: 2027-12-31
releases:
  cpi:
    name: Consumer Price Index
    short: CPI
    time: "08:30"
    source: https://example.test
    dates:
      2026-12: %s
"""


def small(tmp_path, date="2027-01-13", **swap):
    text = SMALL % date
    for a, b in swap.items():
        text = text.replace(a, b)
    (tmp_path / "us.yaml").write_text(text)
    return build_events(tmp_path, dt.date(2026, 12, 10))["events"]


def test_a_moved_release_keeps_its_id(tmp_path):
    [before] = small(tmp_path)
    [after] = small(tmp_path, '{date: 2027-01-13, time: "10:00", status: moved}')
    assert after["id"] == before["id"]
    assert after["at"] == before["at"] + 90 * 60
    assert after["status"] == "moved"


def test_mistakes_stop_the_build(tmp_path):
    for bad in ["2027-01-16", "2028-01-13", "soon", "{date: 2027-01-13, status: late}"]:
        with pytest.raises(EventError):
            small(tmp_path, bad)
    with pytest.raises(EventError, match="kind"):
        small(tmp_path, cpi="cpj")
    small(tmp_path)
    (tmp_path / "us2.yaml").write_text(SMALL % "2027-01-14")
    with pytest.raises(EventError, match="twice"):
        build_events(tmp_path, dt.date(2026, 12, 10))


def test_a_period_written_twice_in_one_file_stops_the_build(tmp_path):
    (tmp_path / "us.yaml").write_text(SMALL % "2027-01-13" + "      2026-12: 2027-01-14\n")
    with pytest.raises(EventError, match="twice"):
        load_events(tmp_path / "us.yaml")


def test_a_release_cannot_come_before_the_month_it_reports_on_ends(tmp_path):
    with pytest.raises(EventError, match="before"):
        small(tmp_path, "2026-01-13")


def test_running_out_names_the_kinds_with_no_dates_far_ahead():
    assert running_out(EVENTS, dt.date(2027, 6, 1)) == []
    assert running_out(EVENTS, dt.date(2027, 10, 10)) == ["fomc"]
    assert running_out(EVENTS, dt.date(2028, 1, 5)) == ["cpi", "fomc", "gdp", "nfp", "pce"]


@pytest.mark.parametrize("edit", [
    ("2026-12: 2027-01-13", '2026-12: {date: 2027-01-14, time: "10:00", status: moved}'),
    ("      2026-12: 2027-01-08\n", ""),
    ("2027-01: 2027-01-27", "2027-01: {date: 2027-01-27, status: scheduled}"),
])
def test_everyday_corrections_to_the_file_build(tmp_path, edit):
    text = (EVENTS / "us.yaml").read_text()
    assert edit[0] in text
    (tmp_path / "us.yaml").write_text(text.replace(*edit))
    assert doc(tmp_path)["events"]
