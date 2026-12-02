"""The user's own choice for one half hour (a half-hourly tariff) - the other half of the hour stays the planner's."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery, Hour, plan_battery

T0 = datetime(2026, 12, 3, 16, tzinfo=ZoneInfo("Europe/London"))


def _hours():
    return [Hour(T0 + timedelta(minutes=30 * i), 0.30, 0.15, 0.4, 0.0, 0.5) for i in range(8)]


def _bat(force):
    return Battery(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, efficiency=0.9,
                   grid_charge=True, export=True, force=force)


def test_a_half_hour_choice_only_takes_that_half_hour():
    p = plan_battery(_hours(), 60, _bat({"2026-12-03T17:30": "charge"}), end_value=0.2)
    acts = {s.start.strftime("%H:%M"): s.action for s in p.steps}
    assert acts["17:30"] == "charge_grid"
    assert acts["17:00"] != "charge_grid"


def test_an_hour_choice_still_takes_both_halves():
    p = plan_battery(_hours(), 60, _bat({"2026-12-03T17": "charge"}), end_value=0.2)
    acts = {s.start.strftime("%H:%M"): s.action for s in p.steps}
    assert acts["17:00"] == acts["17:30"] == "charge_grid"
