import datetime as dt
from pathlib import Path

import pytest

from marketbell_data.build import SCHEMA, build, build_exchange
from marketbell_data.exchanges import ExchangeError, load, load_all

EXCHANGES = Path(__file__).resolve().parent.parent / "exchanges"
UTC = dt.timezone.utc


def utc(s: str) -> int:
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp())


def day(ex_id: str, date: str) -> list[list]:
    ex = load(EXCHANGES / f"{ex_id}.yaml")
    d = dt.date.fromisoformat(date)
    return build_exchange(ex, d, d)["intervals"]


def regular(ex_id: str, date: str) -> list[tuple[int, int]]:
    return [(a, b) for a, b, k in day(ex_id, date) if k == "regular"]


def test_all_exchange_files_load():
    assert {e.id for e in load_all(EXCHANGES)} == {"XNYS", "XLON", "XETR", "XTKS", "XHKG", "XSES"}


def test_document_shape():
    doc = build(EXCHANGES, dt.date(2026, 12, 9), now=dt.datetime(2026, 12, 9, tzinfo=UTC))
    assert doc["schema"] == SCHEMA
    assert doc["valid_from"] < doc["generated_at"] < doc["valid_until"]
    for ex in doc["exchanges"]:
        ivs = ex["intervals"]
        assert ivs, ex["id"]
        assert all(a < b for a, b, _ in ivs)
        assert all(prev[1] <= nxt[0] for prev, nxt in zip(ivs, ivs[1:])), ex["id"]
        assert ivs[-1][1] <= ex["valid_until"]


# Daylight saving: the US moves on 8 March 2026, the UK and EU on 29 March, Japan and
# Hong Kong not at all. Between the two dates New York opens an hour earlier for Europe.


def test_nyse_open_follows_us_daylight_saving():
    assert regular("XNYS", "2026-03-06") == [(utc("2026-03-06T14:30"), utc("2026-03-06T21:00"))]
    assert regular("XNYS", "2026-03-09") == [(utc("2026-03-09T13:30"), utc("2026-03-09T20:00"))]


def test_london_moves_three_weeks_after_new_york():
    assert regular("XLON", "2026-03-27") == [(utc("2026-03-27T08:00"), utc("2026-03-27T16:30"))]
    assert regular("XLON", "2026-03-30") == [(utc("2026-03-30T07:00"), utc("2026-03-30T15:30"))]


def test_tokyo_has_a_lunch_break_and_closes_at_1530():
    assert day("XTKS", "2026-12-09") == [
        [utc("2026-12-09T00:00"), utc("2026-12-09T02:30"), "regular"],
        [utc("2026-12-09T02:30"), utc("2026-12-09T03:30"), "break"],
        [utc("2026-12-09T03:30"), utc("2026-12-09T06:30"), "regular"],
    ]


def test_nyse_early_close_shortens_regular_and_post():
    assert day("XNYS", "2026-11-27") == [
        [utc("2026-11-27T02:00"), utc("2026-11-27T09:00"), "overnight"],
        [utc("2026-11-27T09:00"), utc("2026-11-27T14:30"), "pre"],
        [utc("2026-11-27T14:30"), utc("2026-11-27T18:00"), "regular"],
        [utc("2026-11-27T18:00"), utc("2026-11-27T22:00"), "post"],
    ]


def test_holiday_and_weekend_have_no_sessions_and_holiday_is_an_event():
    assert day("XNYS", "2026-12-25") == []
    assert day("XNYS", "2026-12-26") == []
    ex = load(EXCHANGES / "XNYS.yaml")
    events = build_exchange(ex, dt.date(2026, 12, 20), dt.date(2026, 12, 31))["events"]
    assert [(e["date"], e["kind"]) for e in events] == [("2026-12-24", "special"), ("2026-12-25", "holiday")]
    assert events[0]["regular_close"] == "13:00"


def test_hong_kong_half_day_has_no_afternoon():
    assert day("XHKG", "2026-12-24") == [[utc("2026-12-24T01:30"), utc("2026-12-24T04:00"), "regular"]]


def test_output_stops_at_covered_through():
    ex = load(EXCHANGES / "XNYS.yaml")
    out = build_exchange(ex, dt.date(2027, 12, 28), dt.date(2028, 1, 10))
    assert max(b for _, b, _ in out["intervals"]) <= out["valid_until"]
    assert dt.datetime.fromtimestamp(out["valid_until"], UTC).date() <= dt.date(2028, 1, 1)


def test_sgx_half_days_and_2027_holidays():
    assert day("XSES", "2026-12-24") == [[utc("2026-12-24T01:00"), utc("2026-12-24T04:00"), "regular"]]
    assert day("XSES", "2027-02-05") == [[utc("2027-02-05T01:00"), utc("2027-02-05T04:00"), "regular"]]
    for closed in ["2027-02-08", "2027-03-10", "2027-05-20", "2027-10-28"]:
        assert day("XSES", closed) == [], closed
    # A full day breaks for lunch, 12:00-13:00; a half day has only the morning.
    assert day("XSES", "2027-02-09") == [
        [utc("2027-02-09T01:00"), utc("2027-02-09T04:00"), "regular"],
        [utc("2027-02-09T04:00"), utc("2027-02-09T05:00"), "break"],
        [utc("2027-02-09T05:00"), utc("2027-02-09T09:00"), "regular"],
    ]


def test_nyse_overnight_starts_the_evening_before():
    # Monday 14 Dec 2026's overnight session runs from Sunday 21:00 to Monday 04:00 New York.
    assert day("XNYS", "2026-12-14")[0] == [utc("2026-12-14T02:00"), utc("2026-12-14T09:00"), "overnight"]


def test_nyse_has_an_hours_pause_and_no_friday_night():
    ex = load(EXCHANGES / "XNYS.yaml")
    ivs = build_exchange(ex, dt.date(2026, 12, 10), dt.date(2026, 12, 14))["intervals"]
    starts = {a for a, _, _ in ivs}
    ends = {b for _, b, _ in ivs}
    # Thursday: after-hours end 20:00, overnight for Friday starts 21:00.
    assert utc("2026-12-11T01:00") in ends and utc("2026-12-11T02:00") in starts
    # Nothing between Friday 20:00 and Sunday 21:00.
    assert not [iv for iv in ivs if utc("2026-12-12T01:00") < iv[1] and iv[0] < utc("2026-12-14T02:00")]


def test_no_overnight_into_a_holiday():
    ex = load(EXCHANGES / "XNYS.yaml")
    ivs = build_exchange(ex, dt.date(2026, 12, 24), dt.date(2026, 12, 28))["intervals"]
    # Christmas Eve closes early; nothing again until Sunday 27th at 21:00, for Monday.
    after_eve = [iv for iv in ivs if iv[0] >= utc("2026-12-24T22:00")]
    assert after_eve[0] == [utc("2026-12-28T02:00"), utc("2026-12-28T09:00"), "overnight"]


def test_session_from_the_previous_day_is_refused_if_it_overlaps(tmp_path):
    p = tmp_path / "XBAD.yaml"
    p.write_text(
        "id: XBAD\nname: Bad\nshort: BAD\ntimezone: UTC\ncovered_through: 2026-12-31\n"
        "trading_days: [mon]\nsessions:\n  - [regular, '09:00', '10:00']\n"
        "  - [overnight, '21:00', '04:00', previous_day]\n"
    )
    with pytest.raises(ExchangeError, match="overlap or are out of order"):
        load(p)


def test_bad_file_is_refused(tmp_path):
    p = tmp_path / "XBAD.yaml"
    p.write_text(
        "id: XBAD\nname: Bad\nshort: BAD\ntimezone: UTC\ncovered_through: 2026-12-31\n"
        "trading_days: [mon]\nsessions:\n  - [regular, '10:00', '09:00']\n"
    )
    with pytest.raises(ExchangeError, match="starts at or after"):
        load(p)


def test_nyse_after_hours_end_early_before_christmas_2027():
    d = day("XNYS", "2027-12-23")
    assert d[-2] == [utc("2027-12-23T14:30"), utc("2027-12-23T21:00"), "regular"]
    assert d[-1] == [utc("2027-12-23T21:00"), utc("2027-12-23T22:00"), "post"]
    # Christmas observed on Friday 24th: nothing until Sunday evening.
    assert day("XNYS", "2027-12-24") == []
