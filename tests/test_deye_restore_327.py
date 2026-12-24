"""#327: the self-test's sale set Deye's "Limit control mode" to "Selling first"; the owner's own mode wasn't
remembered first, so the normal step had nothing to put back - it sold on at 1.2 kW. Remembered at the sale now."""
import inspect
from types import SimpleNamespace

from energy_pilot import selftest
from energy_pilot.control import Controller


def _ctl():
    c = Controller.__new__(Controller)
    st = {"select.klatremishw_deye_limit_control_mode": {"state": "Zero export to CT"}}
    saved = {}
    c.ov = SimpleNamespace(settings=saved, save=lambda d: saved.update(d))
    c.ha = SimpleNamespace(states=st)
    c.profile_key = lambda p: "deye_esphome"
    c.is_battery = lambda p: True
    c.behind_emma = lambda: False
    c._pool = lambda p: list(st)
    return c, st


def test_remembered_at_the_sale_and_put_back_at_normal():
    c, st = _ctl()
    assert c._restore("battery", "export") == []
    st["select.klatremishw_deye_limit_control_mode"]["state"] = "Selling first"
    back = c._restore("battery", "normal")
    assert back == [{"domain": "select", "service": "select_option",
                     "data": {"entity_id": "select.klatremishw_deye_limit_control_mode", "option": "Zero export to CT"}}]


def test_the_self_test_remembers_before_selling():
    src = inspect.getsource(selftest)
    assert 'self.ctl._restore("battery", "export")' in src
