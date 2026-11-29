"""The car that won't be ready in time is said, and the car with least time to spare gets the fuse first."""
from datetime import datetime, timedelta

from energy_pilot.engine import Hour, shortfall

T = datetime(2026, 12, 1, 0)


def _hours(n=8):
    return [Hour(T + timedelta(hours=i), 1.0, 0.0, 0.5, 0.0) for i in range(n)]


def test_short_when_the_planned_hours_dont_reach():
    hrs = _hours()
    got = shortfall(hrs, [T, T + timedelta(hours=1)], 7.0, 20.0, T + timedelta(hours=6))
    assert got == {"short_kwh": 6.0, "ready": (T + timedelta(hours=6)).isoformat()}


def test_nothing_short_when_it_gets_there_or_no_time_is_set():
    hrs = _hours()
    assert "short_kwh" not in shortfall(hrs, [T, T + timedelta(hours=1), T + timedelta(hours=2)], 7.0, 20.0, T + timedelta(hours=6))
    assert shortfall(hrs, [], 7.0, 20.0, None) == {}


def test_only_the_time_before_leaving_counts():
    hrs = _hours()
    # at 00:30 the first slot has half an hour left, and leaving at 02:30 cuts the third
    got = shortfall(hrs, [T, T + timedelta(hours=1), T + timedelta(hours=2)], 8.0, 16.0, T + timedelta(hours=2, minutes=30),
                    T + timedelta(minutes=30))
    assert "short_kwh" not in got  # 4 + 8 + 4 = 16 kWh: just there
    got = shortfall(hrs, [T, T + timedelta(hours=1), T + timedelta(hours=2)], 8.0, 18.0, T + timedelta(hours=2, minutes=30),
                    T + timedelta(minutes=30))
    assert got["short_kwh"] == 2.0  # (the whole slots would have said 24 kWh - enough)
