"""Found by review: a slot left out of the plan shifted the rest, and the autumn night's repeated hour."""
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery, Hour, carried_out, plan_battery, split_slots

CPH = ZoneInfo("Europe/Copenhagen")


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


def test_repeated_hour_takes_its_own_prices():
    from energy_pilot.pricefeed import _key

    second = datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc).astimezone(CPH)  # 02:00 the second time (CET)
    first = datetime(2026, 10, 25, 0, 0, tzinfo=timezone.utc).astimezone(CPH)
    q = lambda t, i: (t.astimezone(timezone.utc) + timedelta(minutes=15 * i)).astimezone(CPH)  # noqa: E731 (real time)
    prices = {_key(q(first, i), CPH): 9.0 for i in range(4)}
    prices.update({_key(q(second, i), CPH): 1.0 + i for i in range(4)})
    slots = split_slots([Hour(second, 5.0, 0.0, 0.4, 0.0)], prices, second)
    assert [s.price for s in slots] == [1.0, 2.0, 3.0, 4.0]  # not the first 02:00's 9.0, nor the hour's 5.0


def test_year_what_if_only_with_a_year_of_days():
    from energy_pilot import whatif

    b = Battery(capacity_kwh=10, min_soc=10, max_charge_kw=3, max_discharge_kw=3, efficiency=0.9)
    day = lambda d: [(f"2026-{1 + d // 28:02d}-{1 + d % 28:02d}T{h:02d}", {"house": 0.8, "sun": 0.0, "price": 1 + (h >= 17) * 2, "sell": 0.3, "n": 12}) for h in range(24)]
    assert whatif.compute_year([day(d) for d in range(100)], b, timezone.utc) is None
    y = whatif.compute_year([day(d) for d in range(300)], b, timezone.utc)
    assert y and y["days"] == 300 and y["none"] > y["now"]


def test_supplier_windows_become_car_load():
    from energy_pilot.engine import supplier_windows, window_load

    t0 = datetime(2026, 12, 4, 23, 0, tzinfo=timezone.utc)
    states = {"binary_sensor.octopus_energy_a_intelligent_dispatching": {"state": "off", "attributes": {"planned_dispatches": [
        {"start": (t0 + timedelta(minutes=30)).isoformat(), "end": (t0 + timedelta(hours=2)).isoformat(), "charge_in_kwh": -6.0}]}}}
    win = supplier_windows(states)
    assert len(win) == 1 and win[0][2] == 6.0
    hours = [Hour(t0 + timedelta(hours=i), 0.1, 0.0, 0.4, 0.0) for i in range(3)]
    load = window_load(hours, win, 7.0)
    assert abs(sum(load.values()) - 6.0) < 1e-6 and abs(load[t0] - 2.0) < 1e-6  # half an hour of 1.5 h in the first slot


def test_dynamic_export_limit_from_a_sensor_only():
    from energy_pilot.engine import dynamic_export_kw

    assert dynamic_export_kw({"sensor.inv_dynamic_export_limit": {"state": "1500", "attributes": {"unit_of_measurement": "W"}}}) == 1.5
    assert dynamic_export_kw({"number.inv_export_limit": {"state": "0", "attributes": {"unit_of_measurement": "W"}}}) is None
    assert dynamic_export_kw({}) is None
