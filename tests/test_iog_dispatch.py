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


def test_the_rest_of_a_half_hour_stays_cheap_after_the_car_stops():
    # the car charged 08:35-08:40: at 08:45 it has stopped, but Octopus prices 08:30-09:00 cheap all through
    h = dispatch_peak(_day(), WIN, T0 + timedelta(hours=8, minutes=45), 0.0, UTC, {T0 + timedelta(hours=8, minutes=30)})
    assert h[17].price == 0.07


def test_see_dispatch_remembers_the_half_hour():
    from types import SimpleNamespace
    from energy_pilot.engine import Engine

    e = Engine.__new__(Engine)
    e.ha = SimpleNamespace(states={"binary_sensor.octopus_intelligent_dispatching": {"state": "on", "attributes": {
        "planned_dispatches": [{"start": (T0 + timedelta(hours=8, minutes=30)).isoformat(), "end": (T0 + timedelta(hours=9)).isoformat()}]}}})
    assert e.see_dispatch(T0 + timedelta(hours=8, minutes=36), 7000.0)
    assert not e.see_dispatch(T0 + timedelta(hours=8, minutes=37), 7000.0)  # already known
    assert e._iog_charged == {T0 + timedelta(hours=8, minutes=30)}
    assert not e.see_dispatch(T0 + timedelta(hours=10), 7000.0)  # outside the window: not the supplier's slot
