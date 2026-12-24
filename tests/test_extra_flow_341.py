"""#341: the extra load's own meter (a Stiebel Eltron heat pump) shows in the energy flow as its own circle."""

import json

from energy_pilot.overview import Overview


class HA:
    def __init__(self, states):
        self.states, self.config = states, {"time_zone": "Europe/Berlin"}


def _ov(tmp_path, states, roles):
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": roles}))
    return Overview(HA(states), tmp_path)


def test_heat_pump_is_shown_with_its_power(tmp_path):
    e = "sensor.keller_stiebel_eltron_wpmsystem_inverter_aufnahmeleistung"
    o = _ov(tmp_path, {e: {"state": "0.5", "attributes": {"unit_of_measurement": "kW", "friendly_name": "WPMsystem Aufnahmeleistung"}}},
            {"extra_load_power": e})
    assert o._extra_now(o.ha.states) == {"power": 500, "heat": True}


def test_other_loads_are_not_called_a_heat_pump(tmp_path):
    e = "sensor.pool_power"
    o = _ov(tmp_path, {e: {"state": "1200", "attributes": {"unit_of_measurement": "W", "friendly_name": "Pool"}}}, {"extra_load_power": e})
    assert o._extra_now(o.ha.states) == {"power": 1200, "heat": False}


def test_nothing_without_the_role_or_a_reading(tmp_path):
    assert _ov(tmp_path, {}, {})._extra_now({}) is None
    e = "sensor.wp"
    o = _ov(tmp_path, {e: {"state": "unavailable", "attributes": {"unit_of_measurement": "W"}}}, {"extra_load_power": e})
    assert o._extra_now(o.ha.states) is None


def test_its_meter_picked_as_the_forecast_still_shows(tmp_path):
    # the tester's own setup in 1.46.0: the meter under "Extra load (forecast)", its power field left empty
    e = "sensor.keller_stiebel_eltron_wpmsystem_inverter_aufnahmeleistung"
    st = {e: {"state": "0.0", "attributes": {"unit_of_measurement": "kW", "device_class": "power",
                                              "friendly_name": "Stiebel Eltron Inverter Aufnahmeleistung"}}}
    o = _ov(tmp_path, st, {"extra_load": e, "extra_load_power": ""})
    assert o._extra_now(o.ha.states) == {"power": 0, "heat": True}
    assert o.role_all("extra_load_power") == []  # the plan takes nothing out of the house for it
    # a real forecast in that field isn't a meter
    f = {"sensor.hp_forecast": {"state": "3", "attributes": {"unit_of_measurement": "kWh", "hourly_kwh": [0.5, 0.4]}}}
    assert _ov(tmp_path, f, {"extra_load": "sensor.hp_forecast"})._extra_now(f) is None


def test_without_a_forecast_the_heat_pump_stays_in_the_house_use():
    # #119: with only its meter chosen, the plan must still count the heat pump - as part of the house
    from types import SimpleNamespace

    from energy_pilot.engine import Engine

    meter = "sensor.hp_power"
    states = {meter: {"state": "2000", "attributes": {"unit_of_measurement": "W"}},
              "sensor.hp_forecast": {"state": "3", "attributes": {"hourly_kwh": [0.5, 0.4]}}}
    roles = {"extra_load_power": [meter], "extra_load": []}
    e = Engine.__new__(Engine)
    e.ha = SimpleNamespace(states=states)
    e.ov = SimpleNamespace(role_all=lambda r: roles.get(r, []))
    assert e.house_without_extra(3000) == 3000
    roles["extra_load"] = ["sensor.hp_forecast"]  # with its own forecast: planned from that, taken out of the house
    assert e.house_without_extra(3000) == 1000
