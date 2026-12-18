"""Impossible battery readings are set aside: a level that jumps further than the battery could move (a Modbus link
coming back with an all-zero read, a sudden 0 %), a power no battery has (billions of watts from a local API). The
last good reading stands in for a while, then the battery is unknown. The first reading is always taken."""

import json

from energy_pilot import batteries
from energy_pilot.overview import Overview


def test_the_first_reading_is_always_taken():
    mem = {}
    assert batteries.screen_soc(mem, "b", 7.0, 10, 5, 1000.0) == 7.0  # nothing before it: the self-test, a new setup
    assert batteries.screen_soc(mem, "b", 3.0, 10, 5, 1010.0) == 3.0
    # (only a first 0 waits: a link coming back reads 0 - #254)


def test_a_jump_the_battery_cant_make_is_rejected():
    mem = {}
    assert batteries.screen_soc(mem, "b", 60.0, 10, 5, 1000.0) == 60.0
    # a minute later: 5 kW on 10 kWh moves at most 2 x 5 / 10 x 100 / 60 = 1.7 points (+5 margin)
    assert batteries.screen_soc(mem, "b", 61.0, 10, 5, 1060.0) == 61.0
    assert batteries.screen_soc(mem, "b", 30.0, 10, 5, 1120.0) is None
    assert batteries.held_soc(mem, "b", 1120.0) == 61.0  # the last good one stands in …
    assert batteries.held_soc(mem, "b", 1060.0 + batteries.SOC_GRACE_S + 1) is None  # … for a while


def test_a_sudden_zero_waits_until_the_battery_could_be_there():
    mem = {}
    batteries.screen_soc(mem, "b", 50.0, 10, 5, 0.0)
    for t in range(60, 1500, 60):  # 0 % read again and again: never taken for being steady
        assert batteries.screen_soc(mem, "b", 0.0, 10, 5, float(t)) is None
    # (50 - 5) points at 100 points an hour: possible after 27 minutes
    assert batteries.screen_soc(mem, "b", 0.0, 10, 5, 1700.0) == 0.0


def test_a_new_level_that_keeps_reading_is_taken():
    """A BMS that recalibrates jumps for real: the same new level for SOC_GRACE_S is believed."""
    mem = {}
    batteries.screen_soc(mem, "b", 80.0, 48, 3, 0.0)
    assert batteries.screen_soc(mem, "b", 40.0, 48, 3, 60.0) is None
    assert batteries.screen_soc(mem, "b", 40.0, 48, 3, 60.0 + batteries.SOC_GRACE_S - 1) is None
    assert batteries.screen_soc(mem, "b", 40.0, 48, 3, 60.0 + batteries.SOC_GRACE_S) == 40.0
    assert batteries.screen_soc(mem, "b", 39.0, 48, 3, 60.0 + batteries.SOC_GRACE_S + 60) == 39.0


def test_a_power_no_battery_has_is_rejected():
    mem = {}
    assert batteries.screen_power(mem, "p", -4000.0, 5, 0.0) == -4000.0
    assert batteries.screen_power(mem, "p", 4.29e12, 5, 30.0) == -4000.0  # the last good power, for a moment
    assert batteries.screen_power(mem, "p", 4.29e12, 5, 30.0 + batteries.POWER_GRACE_S + 1) is None
    assert batteries.screen_power(mem, "p", 25000.0, 5, 200.0) == 25000.0  # 3 x 5 kW is 15, but never below 30 kW
    assert batteries.screen_power(mem, "p", 40000.0, 15, 210.0) == 40000.0  # 3 x 15 kW


def _ov(tmp_path, states, extra=None):
    class HA:
        config = {"time_zone": "UTC"}

    HA.states = states
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({
        "roles": {"battery_soc": "sensor.v1_soc", "battery_power": "sensor.v1_power"}, "battery_kwh": 10, "battery_charge_kw": 5,
        **({"batteries": [extra]} if extra else {})}))
    return Overview(HA(), tmp_path)


def _pct(v):
    return {"state": str(v), "attributes": {"unit_of_measurement": "%", "device_class": "battery"}}


def _w(v):
    return {"state": str(v), "attributes": {"unit_of_measurement": "W"}}


def test_flow_holds_the_last_level_for_a_false_zero(tmp_path):
    st = {"sensor.v1_soc": _pct(62), "sensor.v1_power": _w(-1500)}
    ov = _ov(tmp_path, st)
    assert ov.flow()["soc"] == 62
    st["sensor.v1_soc"], st["sensor.v1_power"] = _pct(0), _w(4.29e12)  # the all-zero read after a reconnect
    f = ov.flow()
    assert f["soc"] == 62 and f["battery"] == -1500


def test_flow_rejects_an_extra_batterys_jump(tmp_path):
    st = {"sensor.v1_soc": _pct(60), "sensor.v1_power": _w(0), "sensor.v2_soc": _pct(40)}
    ov = _ov(tmp_path, st, {"soc": "sensor.v2_soc", "kwh": 10})
    assert ov.flow()["soc"] == 50
    st["sensor.v2_soc"] = _pct(0)
    f = ov.flow()
    assert f["soc"] == 50 and f["batteries"][1]["soc"] is None  # held for the plan, the pack itself unknown


def test_solax_export_amount_is_not_put_back_173():
    from energy_pilot.selftest import SelfTest

    calls = SelfTest._restore_calls({"number.solax_inverter_grid_export_limit": "-181", "number.solax_inverter_battery_minimum_capacity": "10"})
    assert [c["data"]["entity_id"] for c in calls] == ["number.solax_inverter_battery_minimum_capacity"]
