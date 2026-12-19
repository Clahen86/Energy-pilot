"""#145: the owner's choice - the home battery never charges the car, Energy Pilot's own car neither."""
from test_foreign_car_hold import _ctl


def test_own_car_holds_with_the_choice():
    c = _ctl(11000, car_mode="control")
    c.ov.settings["car_not_battery"] = True
    w = c.intents()["battery"]
    # a battery whose discharge can be limited covers the house only (#259) - one that can't holds
    assert w["intent"] == "normal" and w["ctx"]["max_power_w"] == 800 and c.car_house_only
    c.ov.settings["inverter_profile"] = "marstek"
    assert c.intents()["battery"]["intent"] == "hold"


def test_own_car_without_the_choice_as_before():
    assert _ctl(11000, car_mode="control").intents()["battery"]["intent"] == "normal"


def test_sun_covering_the_car_still_normal():
    c = _ctl(3000, pv=5000, car_mode="control")
    c.ov.settings["car_not_battery"] = True
    assert c.intents()["battery"]["intent"] == "normal"


def test_a_car_starting_wakes_the_battery_round_189():
    """#189: the minute loop sees a car start (or stop) before the 5-minute round - the condition main.py wakes on."""
    c = _ctl(4519, car_mode="control")
    c.ov.settings["car_not_battery"] = True
    c.car_hold = False
    assert c._foreign_car(c.ov.flow()) != bool(c.car_hold)  # starts: wake
    c.car_hold = True
    assert c._foreign_car(c.ov.flow()) == bool(c.car_hold)  # holding while it charges: no wake
    stopped = _ctl(0, car_mode="control")
    stopped.ov.settings["car_not_battery"] = True
    stopped.car_hold = True
    assert stopped._foreign_car(stopped.ov.flow()) != bool(stopped.car_hold)  # done: wake, back to normal
