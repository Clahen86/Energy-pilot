from energy_pilot import adapters as A
from energy_pilot import control as C

ENTS = ["button.nexblue_nb1620b_start_charging", "button.nexblue_nb1620b_stop_charging",
        "number.nexblue_nb1620b_current_limit", "select.nexblue_nb1620b_phase_mode"]


def test_start_and_stop_by_its_buttons():
    on = A.charger_calls("charge", ENTS, None, 10)
    assert on[0]["data"] == {"entity_id": "number.nexblue_nb1620b_current_limit", "value": 10}
    assert on[-1] == {"domain": "button", "service": "press", "data": {"entity_id": "button.nexblue_nb1620b_start_charging"}}
    assert A.charger_calls("stop", ENTS, None, 10) == [
        {"domain": "button", "service": "press", "data": {"entity_id": "button.nexblue_nb1620b_stop_charging"}}]


def test_a_switch_still_comes_first():
    calls = A.charger_calls("stop", ENTS + ["switch.nexblue_charging"], None, 10)
    assert calls == [{"domain": "switch", "service": "turn_off", "data": {"entity_id": "switch.nexblue_charging"}}]


def test_only_both_buttons():
    assert A.charger_buttons(ENTS[:1]) is None


class _Ov:
    def __init__(self):
        self.settings = {"ev_switch": "switch.old_cloud_charging"}
        self.saved = {}

    def role(self, _k):
        return None

    def save(self, d):
        self.saved.update(d)
        self.settings.update(d)


def test_a_chosen_switch_that_is_gone_is_forgotten():
    ctl = C.Controller.__new__(C.Controller)
    ctl.ov, ctl.ha, ctl._devices = _Ov(), type("HA", (), {"states": {}})(), {}
    ctl.entities, ctl.platforms, ctl.car_devices = {}, {}, {}
    ctl.car_parts = lambda: []
    reg = [{"entity_id": "button.nexblue_nb1620b_start_charging", "device_id": "d1", "platform": "nexblue_modbus"}]
    ctl._chosen_switches(reg, {e["entity_id"]: e for e in reg}, set())
    assert ctl.ov.saved.get("ev_switch", "x") is None and ctl.chosen == {}


def test_a_chosen_switch_that_is_disabled_is_forgotten():
    # report 402: the owner disabled the helper, but it still showed as in use and nothing else could be picked
    ctl = C.Controller.__new__(C.Controller)
    ctl.ov, ctl.ha, ctl._devices = _Ov(), type("HA", (), {"states": {}})(), {}
    ctl.ov.settings["ev_switch"] = "switch.nexblue_oplader"
    ctl.entities, ctl.platforms, ctl.car_devices = {}, {}, {}
    ctl.car_parts = lambda: []
    reg = [{"entity_id": "button.nexblue_nb1620b_start_charging", "device_id": "d1", "platform": "nexblue_modbus"},
           {"entity_id": "switch.nexblue_oplader", "device_id": None, "platform": "template", "disabled_by": "user"}]
    ctl._chosen_switches(reg, {e["entity_id"]: e for e in reg}, set())
    assert ctl.ov.saved.get("ev_switch", "x") is None and ctl.chosen == {}
