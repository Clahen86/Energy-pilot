from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery, Hour, battery_targets, plan_battery, target_levels

TZ = ZoneInfo("Europe/Copenhagen")
T0 = datetime(2026, 11, 11, 22, 0, tzinfo=TZ)


def night(n=12):
    # flat prices: nothing pays, so without a target the battery isn't charged
    return [Hour(T0 + timedelta(hours=i), price=2.0, sell=0.0, house=0.5, sun=0.0) for i in range(n)]


def soc_at(plan, t):
    for s in plan.steps:
        if s.start + timedelta(hours=1) == t:
            return s.soc_end


def test_settings_rows():
    s = {"battery_targets": [{"time": "07:00", "soc": 80}, {"time": "x", "soc": 5}, {"time": "25:00", "soc": 50}]}
    assert battery_targets(s) == ((7, 0, 80.0),)


def test_boundary_found():
    assert target_levels(night(), ((7, 0, 80.0),)) == {9: 80.0}
    assert target_levels(night(), ()) == {}


def test_target_is_reached_even_when_it_does_not_pay():
    b = Battery(capacity_kwh=10, max_charge_kw=3, min_soc=10, efficiency=0.9, grid_max_soc=95)
    free = plan_battery(night(), 20, b, end_value=0.0)
    assert soc_at(free, T0 + timedelta(hours=9)) < 80
    b.targets, b.grid_max_soc = ((7, 0, 80.0),), 95
    p = plan_battery(night(), 20, b, end_value=0.0)
    assert soc_at(p, T0 + timedelta(hours=9)) >= 80


def test_unreachable_target_gets_as_close_as_it_can():
    b = Battery(capacity_kwh=10, max_charge_kw=1, min_soc=10, efficiency=1.0, targets=((0, 0, 100.0),))
    p = plan_battery(night(), 20, b, end_value=0.0)
    assert soc_at(p, T0 + timedelta(hours=2)) >= 36  # two hours at 1 kW: +20 %, less what the house took


# ---------- "charge to X % by then" from an automation (charge_to) ----------
from energy_pilot.engine import add_once, once_targets  # noqa: E402


def test_once_targets_only_future_and_valid():
    s = {"battery_once": [{"at": (T0 + timedelta(hours=8)).isoformat(), "soc": 95},
                          {"at": (T0 - timedelta(hours=1)).isoformat(), "soc": 90},  # passed
                          {"at": "2026-11-12T06:00:00", "soc": 90},  # no time zone
                          {"at": "x", "soc": 50}, {"at": (T0 + timedelta(hours=2)).isoformat(), "soc": 0}]}
    assert once_targets(s, T0) == ((T0 + timedelta(hours=8), 95.0),)
    assert once_targets({}, T0) == ()


def test_add_once_replaces_same_time_and_drops_passed():
    at = T0 + timedelta(hours=8)
    items = [{"at": (T0 - timedelta(hours=1)).isoformat(), "soc": 90}, {"at": at.isoformat(), "soc": 80}]
    out = add_once(items, 95, at, T0)
    assert out == [{"at": at.isoformat(), "soc": 95.0}]
    many = []
    for i in range(7):
        many = add_once(many, 50, T0 + timedelta(hours=i + 1), T0)
    assert len(many) == 5


def test_once_target_is_reached_by_its_time():
    at = T0 + timedelta(hours=8)  # 06:00 the next morning
    b = Battery(capacity_kwh=10, max_charge_kw=3, min_soc=10, efficiency=0.9, grid_max_soc=95, at=((at, 90.0),))
    p = plan_battery(night(), 20, b, end_value=0.0)
    assert soc_at(p, at) >= 90


def test_once_target_between_levels_is_reached():
    # 95 % with 2 % steps from 10 %: a level of its own, not 94 %
    at = T0 + timedelta(hours=8)
    b = Battery(capacity_kwh=10, max_charge_kw=3, min_soc=10, efficiency=0.9, grid_max_soc=95, at=((at, 95.0),))
    assert soc_at(plan_battery(night(), 20, b, end_value=0.0), at) >= 95


def test_at_target_counts_at_the_boundary_before_it():
    q = [Hour(T0 + timedelta(minutes=15 * i), price=2.0, sell=0.0, house=0.1, sun=0.0, length=0.25) for i in range(8)]
    assert target_levels(q, (), ((T0 + timedelta(minutes=35), 80.0),)) == {2: 80.0}  # 22:30, not 22:45


def test_target_past_the_prices_needs_what_cant_go_in_after():
    end = T0 + timedelta(hours=12)
    assert target_levels(night(), (), ((end + timedelta(hours=2), 90.0),), pct_per_h=20.0) == {12: 50.0}
    assert target_levels(night(), (), ((end + timedelta(hours=5), 90.0),), pct_per_h=20.0) == {}
