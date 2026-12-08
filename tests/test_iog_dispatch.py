"""Intelligent Go: a daytime car slot is cheap only if the car really charges - for the battery it counts at the day's
price, unless the car takes power in it now. The night stays cheap."""
from datetime import datetime, timedelta, timezone

from energy_pilot.engine import Hour, dispatch_peak

UTC = timezone.utc
T0 = datetime(2026, 12, 8, 0, 0, tzinfo=UTC)


def _day():
    out = []
    for i in range(48):
        t = T0 + timedelta(minutes=30 * i)
        m = t.hour * 60 + t.minute
        cheap = m < 330 or m >= 1410 or (510 <= m < 540)  # night 23:30-05:30, and the 08:30 car slot
        out.append(Hour(t, 0.07 if cheap else 0.29, 0.15, 0.3, 0.0, 0.5))
    return out


WIN = [(T0 + timedelta(hours=8, minutes=30), T0 + timedelta(hours=9), None),
       (T0 + timedelta(hours=1), T0 + timedelta(hours=2), None)]


def test_daytime_car_slot_counts_as_peak_for_the_battery():
    h = dispatch_peak(_day(), WIN, T0 + timedelta(hours=7), 0.0, UTC)
    assert h[17].price == 0.29  # 08:30
    assert h[2].price == 0.07  # 01:00, the night: cheap anyway


def test_cheap_when_the_car_really_charges_now():
    h = dispatch_peak(_day(), WIN, T0 + timedelta(hours=8, minutes=40), 7200.0, UTC)
    assert h[17].price == 0.07


def test_slot_now_without_the_car_is_peak():
    h = dispatch_peak(_day(), WIN, T0 + timedelta(hours=8, minutes=40), 50.0, UTC)
    assert h[17].price == 0.29


def test_without_dispatches_nothing_changes():
    d = _day()
    assert [x.price for x in dispatch_peak(d, [], T0, 0.0, UTC)] == [x.price for x in d]
