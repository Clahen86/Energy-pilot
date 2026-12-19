"""#263: a Sungrow (mkaiser) with no battery power filled in - "back to normal" wrote the guess of 3 kW into its own
max charge/discharge power (10600 W), and the battery was held to 3 kW. Now the inverter's own limits, noted while
Energy Pilot only watched, are the battery's power; a hold's tiny limit is never taken for one."""

import time

from energy_pilot import batteries
from energy_pilot.control import Controller

from test_powerwall_teslemetry import OV


class HA:
    def __init__(self, states):
        self.states, self.config = states, {}


class OVS(OV):
    def save(self, d):
        self.settings.update(d)


def _ctl(states, settings=None):
    c = Controller(HA(states), OVS({"battery_soc": "sensor.battery_level"}, {"inverter_profile": "sungrow", **(settings or {})}), None)
    c.entities = {"battery": list(states)}
    c.platforms = {"battery": "template"}
    return c


STATES = {"number.battery_max_charge_power": {"state": "10600.0"}, "number.battery_max_discharge_power": {"state": "10600.0"},
          "select.ems_mode": {"state": "Self-consumption mode (default)"},
          "select.battery_forced_charge_discharge": {"state": "Stop (default)"},
          "number.battery_forced_charge_discharge_power": {"state": "0"}}


def test_noted_while_watching_and_used():
    c = _ctl(dict(STATES))
    c.note_own_limits()
    assert c.own_limits_kw() == (10.6, 10.6)
    assert batteries.main_kw({}, None, c.own_limits_kw()) == (10.6, 10.6)


def test_a_hold_limit_is_not_noted():
    c = _ctl(dict(STATES))
    c.note_own_limits()
    c.ha.states["number.battery_max_discharge_power"] = {"state": "10"}
    c.note_own_limits()
    assert c.own_limits_kw() == (10.6, 10.6)


def test_not_during_or_right_after_a_self_test():
    c = _ctl(dict(STATES), {"selftest": {"started": time.time() - 600, "finished": time.time() - 60}})
    c.note_own_limits()
    assert c.own_limits_kw() == (None, None)


def test_set_power_still_wins():
    assert batteries.main_kw({"battery_charge_kw": 5}, None, (10.6, 10.6)) == (5.0, 5.0)
    assert batteries.main_kw({}, None, None) == (3.0, 3.0)
