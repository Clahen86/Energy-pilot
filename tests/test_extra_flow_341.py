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
