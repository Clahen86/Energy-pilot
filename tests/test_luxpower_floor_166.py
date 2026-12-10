"""#166: Luxpower's on-grid cut-off is never set under its off-grid cut-off (a 10 % under 20 % didn't take)."""
from types import SimpleNamespace

from energy_pilot import control as C

ENTS = ["number.lxp_on_grid_cut_off_soc", "number.lxp_off_grid_cut_off_soc"]


def _ctl(off):
    c = C.Controller.__new__(C.Controller)
    c.ha = SimpleNamespace(states={"number.lxp_off_grid_cut_off_soc": {"state": str(off)}})
    c.profile_key = lambda part="battery": "luxpower"
    c._pool = lambda part="battery": ENTS
    return c


def _call(v):
    return [{"domain": "number", "service": "set_value", "data": {"entity_id": "number.lxp_on_grid_cut_off_soc", "value": v}}]


def test_raised_to_the_off_grid_cut_off():
    assert _ctl(20)._floor_from("battery", _call(10))[0]["data"]["value"] == 20


def test_a_higher_value_is_left():
    assert _ctl(20)._floor_from("battery", _call(57))[0]["data"]["value"] == 57
