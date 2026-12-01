"""#84 (Fox ESS): fixes the test found for an older profile ("Feed-in First" -> "Force Charge") were used for whatever the
profile sends now, so hold became Force Charge and normal Force Discharge. A fix only counts for the option it was
found for, and never turns hold/normal/charge into selling (or selling into charging) - nor does the test find one."""

from energy_pilot import control as C
from energy_pilot import selftest as S


class Ov:
    def __init__(self, fixes):
        self.settings = {"profile_fixes": {"battery": fixes}}


def _ctl(fixes):
    ctl = C.Controller.__new__(C.Controller)
    ctl.ov, ctl.ha = Ov(fixes), type("HA", (), {"states": {}})()
    ctl.profile_key = lambda part: "foxess_modbus"
    return ctl


def _sel(opt):
    return [{"domain": "select", "service": "select_option", "data": {"entity_id": "select.work_mode", "option": opt}}]


def test_a_fix_for_another_option_is_not_used():
    ctl = _ctl({"hold": {"select.work_mode": {"from": "Feed-in First", "to": "Force Charge"}}})
    assert ctl._fixed("battery", "hold", _sel("Self Use"))[0]["data"]["option"] == "Self Use"


def test_normal_is_never_fixed_into_discharging():
    ctl = _ctl({"normal": {"select.work_mode": {"from": "Self Use", "to": "Force Discharge"}}})
    assert ctl._fixed("battery", "normal", _sel("Self Use"))[0]["data"]["option"] == "Self Use"


def test_a_good_fix_still_works():
    ctl = _ctl({"charge": {"select.work_mode": {"from": "Force Charge", "to": "Back-up"}}})
    assert ctl._fixed("battery", "charge", _sel("Force Charge"))[0]["data"]["option"] == "Back-up"


def test_the_test_tries_no_option_the_other_way():
    t = S.SelfTest.__new__(S.SelfTest)
    opts = ["Self Use", "Feed-in First", "Back-up", "Force Charge", "Force Discharge"]
    t.ctl = type("Ctl", (), {"ha": type("HA", (), {"states": {"select.work_mode": {"attributes": {"options": opts}}}})()})()
    tried = [o for _, o in t._alternatives(_sel("Self Use"), "normal")]
    assert "Force Discharge" not in tried and "Feed-in First" not in tried
    tried = [o for _, o in t._alternatives(_sel("Force Discharge"), "export")]
    assert "Force Charge" not in tried
