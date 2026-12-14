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


def test_dispatch_sensor_decides_when_there():
    off = {**RATE, "binary_sensor.octopus_energy_a_1_intelligent_dispatching": {"state": "off", "attributes": {"planned_dispatches": []}}}
    assert iog_cheap_now(off, NOW, 7485) is None  # a bump charge at the peak price
    on = {**RATE, "binary_sensor.octopus_energy_a_1_intelligent_dispatching": {"state": "on", "attributes": {}}}
    assert iog_cheap_now(on, NOW, 7485) == 0.066
    planned = {**RATE, "binary_sensor.octopus_energy_a_1_intelligent_dispatching": {"state": "off", "attributes": {"planned_dispatches": [
        {"start": (NOW - timedelta(minutes=15)).isoformat(), "end": (NOW + timedelta(minutes=45)).isoformat(), "charge_in_kwh": -3.5}]}}}
    assert iog_cheap_now(planned, NOW, 7485) == 0.066
