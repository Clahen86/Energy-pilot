"""Settings by part, one price choice (#217) and the charger's 1/3-phase control picked by hand (#233)."""
from types import SimpleNamespace

from energy_pilot import adapters, chargers
from energy_pilot.control import Controller
from energy_pilot.overview import Overview

ALFEN = "select.alfen_usable_phases"
ST = {ALFEN: {"state": "3 phases", "attributes": {"options": ["1 phase", "3 phases"], "friendly_name": "Alfen usable phases"}},
      "select.heat_pump_phase_mode": {"state": "a", "attributes": {"options": ["a", "b"]}},
      "select.charger_mode": {"state": "1", "attributes": {"options": ["1", "3"]}},
      "select.alfen_box": {"state": "1P", "attributes": {"options": ["1P", "3P"], "friendly_name": "Number of phases"}}}


def _ctl(settings, entities=None):
    c = Controller.__new__(Controller)
    c.ov, c.ha = SimpleNamespace(settings=settings), SimpleNamespace(states=ST)
    c.entities = entities or {"car": ["switch.alfen_charger_enabled"]}
    c.car_parts = lambda: ["car2"]
    c._phase_at, c._phase_refused = {}, {}
    return c


def test_only_controls_with_both_phases_are_offered():
    reg = [{"entity_id": "select.alfen_box", "device_id": "box", "platform": "modbus"}]
    assert [o["entity_id"] for o in chargers.phase_options(reg, ST, {"box"})] == ["select.alfen_box", ALFEN]  # the charger's own first


def test_picked_control_is_used():
    c = _ctl({"ev_phase_switch": True, "ev_phase_ctl": ALFEN})
    assert c._phase_settings("car", c.ov.settings) == {"phase_switch": True, "phase_now": 3, "phase_lock": False}
    call = c._phase_call("car", {"intent": "charge", "ctx": {"phases": 1}})
    assert call == [{"domain": "select", "service": "select_option", "data": {"entity_id": ALFEN, "option": "1 phase"}, "phase": "car"}]
    assert c._phase_call("car", {"intent": "charge", "ctx": {"phases": 3}}) == []  # already there


def test_nothing_picked_or_gone_is_as_before():
    assert _ctl({"ev_phase_switch": True}).phase_ctl("car") is None
    assert _ctl({"ev_phase_ctl": "select.gone"}).phase_ctl("car") is None
    assert _ctl({"ev_phase_ctl": "select.gone"}, {"car": [ALFEN]}).phase_ctl("car")["entity"] == ALFEN


def test_extra_charger_has_its_own():
    c = _ctl({"ev_phase_ctl": ALFEN, "chargers": [{"power": "sensor.p2", "phase_ctl": "select.alfen_box"}]})
    assert c.phase_ctl("car2")["entity"] == "select.alfen_box" and c.phase_ctl("car")["entity"] == ALFEN


def test_a_name_without_phase_only_when_picked():
    assert adapters.phase_control(["select.charger_mode"], ST) is None
    assert adapters.phase_control(["select.charger_mode"], ST, picked=True)["now"] == 1


def test_contract_passes_over_the_price_sensor():
    ov = Overview.__new__(Overview)
    ov.ha = SimpleNamespace(states={"sensor.p": {"state": "0.3", "attributes": {}}}, config={"country": "IT"})
    for src, want in ((None, "sensor.p"), ("deal", None), ("spot", None)):
        ov.settings = {"roles": {"price": "sensor.p"}, "price_source": src}
        assert ov.role("price") == want, src
