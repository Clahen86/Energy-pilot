"""#204: Intelligent Octopus Go - while the car charges in Octopus' slot the whole house is on the cheap rate, though the
price sensor still shows the peak 36p."""
from datetime import datetime, timedelta, timezone

from energy_pilot.engine import iog_cheap_now

NOW = datetime(2026, 12, 13, 21, 45, tzinfo=timezone.utc)
RATE = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {
    "state": "0.362828", "attributes": {"tariff": "E-1R-IOG-SMB-VAR-24-10-29-L", "is_export": False, "current_day_min_rate": 0.066}}}


def test_car_charging_without_a_dispatch_sensor_is_cheap():
    assert iog_cheap_now(RATE, NOW, 7485) == 0.066


def test_not_without_the_car():
    assert iog_cheap_now(RATE, NOW, 3) is None


def test_not_on_another_tariff():
    st = {k: {**v, "attributes": {**v["attributes"], "tariff": "E-1R-AGILE-24-10-01-L"}} for k, v in RATE.items()}
    assert iog_cheap_now(st, NOW, 7485) is None


def test_a_late_dispatch_sensor_doesnt_decide():
    # #259: Octopus' sensor often hears of a slot late - billed cheap; the car taking power is the slot
    off = {**RATE, "binary_sensor.octopus_energy_a_1_intelligent_dispatching": {"state": "off", "attributes": {"planned_dispatches": []}}}
    assert iog_cheap_now(off, NOW, 7485) == 0.066


def test_a_charge_octopus_doesnt_plan_is_peak():
    for e, st in (("switch.octopus_energy_a_1_intelligent_bump_charge", "on"),
                  ("switch.octopus_energy_a_1_intelligent_smart_charge", "off"),
                  ("select.ohme_home_pro_charge_mode", "max_charge"),
                  ("switch.ohme_home_pro_max_charge", "on")):
        assert iog_cheap_now({**RATE, e: {"state": st}}, NOW, 7485) is None, e
    calm = {**RATE, "switch.octopus_energy_a_1_intelligent_bump_charge": {"state": "off"},
            "switch.octopus_energy_a_1_intelligent_smart_charge": {"state": "on"},
            "select.ohme_home_pro_charge_mode": {"state": "smart_charge"}}
    assert iog_cheap_now(calm, NOW, 7485) == 0.066


def test_dispatch_sensor_on_or_planned_is_cheap():
    on = {**RATE, "binary_sensor.octopus_energy_a_1_intelligent_dispatching": {"state": "on", "attributes": {}}}
    assert iog_cheap_now(on, NOW, 7485) == 0.066
    planned = {**RATE, "binary_sensor.octopus_energy_a_1_intelligent_dispatching": {"state": "off", "attributes": {"planned_dispatches": [
        {"start": (NOW - timedelta(minutes=15)).isoformat(), "end": (NOW + timedelta(minutes=45)).isoformat(), "charge_in_kwh": -3.5}]}}}
    assert iog_cheap_now(planned, NOW, 7485) == 0.066


def test_a_car_on_the_sun_is_not_an_octopus_slot():
    """Report 383: a zappi putting the summer's surplus into the car - the grid gives little: not Octopus' cheap slot."""
    assert iog_cheap_now(RATE, NOW, 3000, grid_w=200) is None  # mostly sun
    assert iog_cheap_now(RATE, NOW, 3000, grid_w=-500) is None  # selling while it charges
    assert iog_cheap_now(RATE, NOW, 7400, grid_w=7600) == 0.066  # from the grid: the slot
