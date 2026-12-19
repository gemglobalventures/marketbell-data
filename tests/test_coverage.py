import datetime as dt
from pathlib import Path

from marketbell_data.coverage import running_out

XSES = (Path(__file__).resolve().parent.parent / "exchanges" / "XSES.yaml").read_text()


def write(folder: Path, through: str) -> None:
    lines = [f"covered_through: {through}" if l.startswith("covered_through:") else l for l in XSES.splitlines()]
    (folder / "XSES.yaml").write_text("\n".join(lines))


def test_an_exchange_is_named_once_its_last_day_is_under_90_days_away(tmp_path):
    write(tmp_path, "2027-12-31")
    assert running_out(tmp_path, dt.date(2027, 10, 2)) == []
    assert running_out(tmp_path, dt.date(2027, 10, 3)) == ["XSES (ends 2027-12-31)"]
    assert running_out(tmp_path, dt.date(2028, 2, 1)) == ["XSES (ends 2027-12-31)"]


def test_next_years_days_end_the_warning(tmp_path):
    write(tmp_path, "2028-12-31")
    assert running_out(tmp_path, dt.date(2027, 12, 1)) == []
