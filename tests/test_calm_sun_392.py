"""#392: on the sun the car's current changed every half minute and it stopped/started about every 20 minutes."""
from energy_pilot import control as C


def _ctl():
    return C.Controller.__new__(C.Controller)


def sun(a):
    return {"charge": True, "current": a, "sun": True, "why": "sun"}


OFF = {"charge": False, "current": 16, "sun": False, "why": "waiting"}


def test_small_and_early_raises_are_held_drops_go_at_once():
    c = _ctl()
    assert c._calm("car", sun(8), 1000)["current"] == 8      # first
    assert c._calm("car", sun(9), 1010)["current"] == 8      # +1 A: held
    assert c._calm("car", sun(10), 1030)["current"] == 8     # +2 A but too soon
    assert c._calm("car", sun(10), 1130)["current"] == 10    # +2 A after 2 min
    assert c._calm("car", sun(7), 1140)["current"] == 7      # -3 A: at once


def test_min_on_and_min_off_on_the_sun():
    c = _ctl()
    c._calm("car", OFF, 0)                     # known off at start (no wait: t 0, the clock far on)
    assert c._calm("car", sun(8), 10100)["charge"] is True     # starts
    d = c._calm("car", OFF, 10300)               # sun gone after 3 min
    assert d["charge"] is True and d["why"] == "min_on" and d["current"] == 6
    assert c._calm("car", OFF, 10800)["charge"] is False       # after 10 min: stops
    d = c._calm("car", sun(8), 11000)           # sun back after 3 min
    assert d["charge"] is False and d["why"] == "min_off"
    assert c._calm("car", sun(8), 11500)["charge"] is True    # after 10 min


def test_hard_stops_and_planned_are_never_held():
    c = _ctl()
    c._calm("car", OFF, 0)
    c._calm("car", sun(8), 10100)
    assert c._calm("car", {"charge": False, "current": 16, "sun": False, "why": "not_plugged"}, 10150)["charge"] is False
    c2 = _ctl()
    c2._calm("car", OFF, 0)
    c2._calm("car", sun(8), 10100)
    c2._calm("car", OFF, 10800)
    assert c2._calm("car", {"charge": True, "current": 16, "sun": False, "why": "planned"}, 10820)["charge"] is True
