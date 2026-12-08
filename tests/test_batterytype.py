"""The battery's kind is found by itself, and sets the wear, the lowest level and the efficiency."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot import batterytype as bt
from energy_pilot.engine import Battery, Hour, plan_battery


def test_found_from_inverter_setting_model_and_efficiency():
    lead = {"select.deye_battery_type": {"state": "Lead-acid", "attributes": {}}}
    assert bt.detect(lead, None, None, None)["type"] == "lead"
    assert bt.detect({}, "BYD Battery-Box Premium HVS", None, None) == {"type": "lfp", "why": "model", "cycles": None}
    assert bt.detect({}, "Tesla Powerwall 2", None, None)["type"] == "nmc"
    assert bt.detect({}, "Tesla Powerwall 3", None, None)["type"] == "lfp"
    assert bt.detect({}, None, None, 0.68, 5)["type"] == "lead"
    # #133: lithium measured through the inverter gives about 80 % - not lead
    assert bt.detect({}, None, None, 0.796, 5)["type"] == "lfp"
    soc = {"sensor.deye_battery": {"state": "40", "attributes": {"Life Cycle Rating": 6000}}}
    assert bt.detect(soc, None, "sensor.deye_battery", None)["cycles"] == 6000
    assert bt.detect({}, "Growatt SPH", None, None) == {"type": "lfp", "why": "default", "cycles": None}


def test_wear_from_type_or_price():
    assert bt.wear("lfp", "DKK") == 0.133  # 1600 kr/kWh over 6000 cycles, both ways
    assert bt.wear("lead", "DKK") == 0.5
    assert bt.wear("lfp", "DKK", 10, 12000) == 0.1  # paid 12000 kr for 10 kWh
    assert 0.015 < bt.wear("lfp", "EUR") < 0.02


def test_wear_stops_cycling_for_crumbs():
    t0 = datetime(2026, 11, 9, 0, tzinfo=ZoneInfo("Europe/Copenhagen"))
    # 2.00 at night, 2.50 by day: beats the losses and the grid hurdle (2.37) but not those and wear (about 2.64)
    hours = [Hour(t0 + timedelta(hours=i), 2.0 if i < 6 else 2.50, 0.0, 1.0, 0.0) for i in range(24)]
    without = plan_battery(hours, 20, Battery(capacity_kwh=10, grid_charge=True, wear=0.0), end_value=1.8)
    assert any(s.action == "charge_grid" for s in without.steps)
    p = plan_battery(hours, 20, Battery(capacity_kwh=10, grid_charge=True, wear=0.133), end_value=1.8)
    assert not any(s.action == "charge_grid" for s in p.steps)


def test_no_grid_charge_for_a_few_ore():
    # #100: 6.01 at noon kept for 7.28 in the evening saves about 6 % after the loss - not worth buying for
    t0 = datetime(2026, 12, 4, 11, tzinfo=ZoneInfo("Europe/Copenhagen"))
    hours = [Hour(t0, 6.01, 1.07, 0.89, 0.0)] + [Hour(t0 + timedelta(hours=i), 7.28, 0.0, 1.5, 0.0) for i in range(1, 7)]
    p = plan_battery(hours, 50, Battery(capacity_kwh=10, min_soc=10, grid_charge=True, efficiency=0.886, wear=0.027), end_value=1.0)
    assert p.steps[0].action != "charge_grid"
    # a real gap still charges: 2.72 at night for 7.28
    hours[0] = Hour(t0, 2.72, 0.0, 0.5, 0.0)
    p = plan_battery(hours, 50, Battery(capacity_kwh=10, min_soc=10, grid_charge=True, efficiency=0.886, wear=0.027), end_value=1.0)
    assert p.steps[0].action == "charge_grid"
