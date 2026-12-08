"""#130: a battery target marked "sun only" - filled from surplus sun as far as it reaches, never bought for."""
from datetime import datetime, timedelta, timezone

from energy_pilot.engine import Hour, battery_targets, sun_reach, target_levels

T0 = datetime(2026, 6, 10, 0, tzinfo=timezone.utc)


def _hours(sun_kwh):
    return [Hour(T0 + timedelta(hours=i), 2.0, 0.3, 0.5, sun_kwh if 9 <= i < 15 else 0.0) for i in range(24)]


def test_settings_carry_the_sun_flag():
    t = battery_targets({"battery_targets": [{"time": "17:00", "soc": 100, "sun": True}, {"time": "07:00", "soc": 50}]})
    assert t == ((17, 0, 100.0, True), (7, 0, 50.0))


def test_plenty_of_sun_keeps_the_full_target():
    h = _hours(3.0)  # 6 h x 2.5 kWh surplus = 15 kWh
    req = target_levels(h, ((17, 0, 100.0, True),), sun_reach=sun_reach(h, 10, 10, 0.95))
    assert req == {17: 100.0}


def test_little_sun_lowers_it_to_what_the_sun_gives():
    h = _hours(1.0)  # 6 x 0.5 kWh = 3 kWh -> 10 % + 3*0.95/10 = 38.5 %
    req = target_levels(h, ((17, 0, 100.0, True),), sun_reach=sun_reach(h, 10, 10, 0.95))
    assert req == {17: 38.5}


def test_no_sun_no_target():
    h = _hours(0.0)
    assert target_levels(h, ((17, 0, 100.0, True),), sun_reach=sun_reach(h, 10, 10, 0.95)) == {}


def test_plain_target_unchanged():
    h = _hours(0.0)
    assert target_levels(h, ((17, 0, 100.0),)) == {17: 100.0}
