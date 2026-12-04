"""Three found by review: an hour pinned after the ready time made the car look covered, a slot left out of the plan
shifted the rest, and the autumn night's repeated hour."""
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery, Hour, carried_out, plan_battery, plan_car, split_slots

CPH = ZoneInfo("Europe/Copenhagen")


def test_pin_after_ready_does_not_count_towards_ready():
    now = datetime(2026, 12, 4, 23, 0, tzinfo=CPH)
    hours = [Hour(now + timedelta(hours=i), 2.0 - 0.1 * i, 0.0, 0.5, 0.0) for i in range(5)]
    got = plan_car(hours, 7.0, 7.4, now + timedelta(hours=2), now, pins={(now + timedelta(hours=3)).strftime("%Y-%m-%dT%H"): "charge"})
    assert now + timedelta(hours=3) in got  # the user's own hour stays
    assert any(t < now + timedelta(hours=2) for t in got)  # and the car is still made ready by 01:00


def test_a_left_out_slot_does_not_shift_the_rest():
    t0 = datetime(2026, 12, 4, 16, 0, tzinfo=CPH)
    hours = [Hour(t0, 2.0, 0.0, float("nan"), 0.0)] + [Hour(t0 + timedelta(hours=i), 2.0 + i, 0.0, 1.0, 0.0) for i in range(1, 6)]
    b = Battery(capacity_kwh=10, min_soc=10, max_charge_kw=3, max_discharge_kw=3, efficiency=0.9)
    plan = plan_battery(hours, 60, b)
    out = carried_out(plan, hours, 60, b)
    assert all(math.isfinite(g) for _soc, g in out) and len(out) == len(plan.steps)


def test_repeated_autumn_hour_gives_no_past_slots():
    now = datetime(2026, 10, 25, 1, 20, tzinfo=timezone.utc).astimezone(CPH)  # 02:20, the second time round
    first = datetime(2026, 10, 25, 0, 0, tzinfo=timezone.utc).astimezone(CPH)  # 02:00 the first time (an hour ago)
    hours = [Hour(first, 1.0, 0.0, 0.4, 0.0), Hour(now.replace(minute=0), 1.0, 0.0, 0.4, 0.0)]
    prices = {first + timedelta(minutes=15 * i): 1.0 for i in range(8)}
    slots = split_slots(hours, prices, now)
    assert all(s.start.timestamp() + 900 > now.timestamp() for s in slots)
