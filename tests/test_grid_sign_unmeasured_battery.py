"""#121: a Powerwall with its level read but not its power - the grid's direction can't be found from the balance."""
from types import SimpleNamespace

from energy_pilot.overview import Overview


def _ov(roles):
    o = Overview.__new__(Overview)
    o.ha = SimpleNamespace(states={})
    o.settings = {"grid_sign_kept": {"entity": "sensor.pw_grid_power", "sign": -1}}
    o.role = lambda r: roles.get(r)
    o.battery_pair = lambda: None
    o.grid_pair = lambda: None
    o.controller = SimpleNamespace(_ent_reg={"sensor.pw_grid_power": {"platform": "powerwall"}})
    o.engine = None
    return o


def test_no_battery_power_no_guess_and_the_wrong_kept_one_is_dropped():
    o = _ov({"grid_power": "sensor.pw_grid_power", "battery_soc": "sensor.pw_charge"})
    assert o.grid_sign() == 1
    o._watch_grid(-408, 1102, 0, None, 0)
    assert not getattr(o, "_grid_votes", [])


def test_with_battery_power_as_before():
    o = _ov({"grid_power": "sensor.pw_grid_power", "battery_soc": "sensor.pw_charge", "battery_power": "sensor.pw_battery_power"})
    assert o.grid_sign() == -1  # the kept one still counts
