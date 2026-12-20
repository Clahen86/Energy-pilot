"""#275: a holiday taught the house forecast a house that uses almost nothing - those days are left out."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import without_away_days

TZ = ZoneInfo("Europe/Brussels")


def _rows(day_kw):
    start = datetime(2026, 11, 1, tzinfo=TZ)
    return [(start + timedelta(days=d, hours=h), kw) for d, kw in enumerate(day_kw) for h in range(24)]


def test_a_holiday_is_left_out():
    days = [1.0] * 14 + [0.2] * 5 + [1.0] * 7
    out = without_away_days(_rows(days), TZ)
    assert len(out) == (len(days) - 5) * 24
    assert all(kw > 0.5 for _t, kw in out)


def test_one_quiet_day_stays():
    days = [1.0] * 10 + [0.2] + [1.0] * 10
    assert len(without_away_days(_rows(days), TZ)) == len(days) * 24


def test_too_little_history_untouched():
    days = [1.0] * 5 + [0.2] * 3
    assert len(without_away_days(_rows(days), TZ)) == len(days) * 24
