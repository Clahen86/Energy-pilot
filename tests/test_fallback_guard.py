"""The way back the integration keeps: only while Energy Pilot holds a battery in a forced mode."""
from energy_pilot import control as C


def _c(mode="control", blocked=None):
    c = C.Controller.__new__(C.Controller)
    c.is_battery = lambda p: p.startswith("bat")
    c.mode = lambda p: mode
    c.blocked = lambda p: blocked
    c.profile_key = lambda p: "tesla"
    c.last = {}
    c.calls = lambda p, w: [{"domain": "select", "service": "select_option", "data": {"entity_id": "select.m", "option": w["intent"]}}]
    return c


def test_way_back_while_forcing():
    fb = _c().fallback("battery", {"intent": "charge", "ctx": {}})
    assert fb == [{"domain": "select", "service": "select_option", "data": {"entity_id": "select.m", "option": "normal"}}]


def test_nothing_to_guard():
    assert _c().fallback("battery", {"intent": "normal", "ctx": {}}) is None
    assert _c(mode="shadow").fallback("battery", {"intent": "charge", "ctx": {}}) is None
    assert _c(blocked="missing_controls").fallback("battery", {"intent": "hold", "ctx": {}}) is None
    assert _c().fallback("car", {"intent": "charge", "ctx": {}}) is None  # a car isn't stopped behind the owner's back


def test_only_profiles_marked_for_it():
    c = _c()
    c.profile_key = lambda p: "victron"  # its normal leaves a setpoint that may still sell: never sent blind
    assert c.fallback("battery", {"intent": "charge", "ctx": {}}) is None


def test_normal_planned_but_a_charge_was_sent_last():
    c = _c()
    c.last = {"battery": {"intent": "charge"}}
    assert c.fallback("battery", {"intent": "normal", "ctx": {}})
