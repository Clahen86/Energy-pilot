"""Intelligent Octopus Go knows one car: another car in the charger is Energy Pilot's to charge again (#252)."""

from datetime import datetime, timezone

from energy_pilot.control import other_car_in
from energy_pilot.engine import iog_cheap_now

SKODA = {"id": "s1", "name": "Skoda", "soc": "sensor.octopus_energy_00_intelligent_state_of_charge"}
CHERY = {"id": "c1", "name": "Chery", "soc": "sensor.jet_battery_level", "plug": "binary_sensor.jet_charge_cable_connected"}
IOG = {"sensor.octopus_energy_electricity_x_current_rate": {"state": "0.3", "attributes": {
    "is_export": False, "tariff": "E-1R-IOG-SMB-FIX-12M-26-06-13-N", "current_day_min_rate": 0.07}}}


def st(car, **kw):
    return {"cars": [SKODA, CHERY], "car_in": {"car": car}, **kw}


def test_chery_in_is_ours():
    assert other_car_in(st("c1"), {}) is True


def test_skoda_in_stays_octopus():
    assert other_car_in(st("s1"), {}) is False


def test_unsure_guess_needs_the_cars_own_plug():
    s = st("c1", car_in_unsure={"car": True})
    assert other_car_in(s, {}) is False
    assert other_car_in(s, {CHERY["plug"]: {"state": "on"}}) is True
    assert other_car_in(st("c1", car_in_unsure={"car": True}, car_in_manual={"car": "c1"}), {}) is True


def test_one_car_or_no_octopus_car_as_before():
    assert other_car_in({"cars": [CHERY], "car_in": {"car": "c1"}}, {}) is False
    assert other_car_in({"cars": [CHERY, {**CHERY, "id": "c2"}], "car_in": {"car": "c1"}}, {}) is False


def test_chery_charging_is_not_octopus_cheap_rate():
    now = datetime(2026, 12, 17, 14, tzinfo=timezone.utc)
    assert iog_cheap_now(IOG, now, 7000) == 0.07
    assert iog_cheap_now(IOG, now, 7000, settings=st("c1")) is None
    assert iog_cheap_now(IOG, now, 7000, settings=st("s1")) == 0.07
