"""#145: the owner's choice - the home battery never charges the car, Energy Pilot's own car neither."""
from test_foreign_car_hold import _ctl


def test_own_car_holds_with_the_choice():
    c = _ctl(11000, car_mode="control")
    c.ov.settings["car_not_battery"] = True
    assert c.intents()["battery"]["intent"] == "hold"


def test_own_car_without_the_choice_as_before():
    assert _ctl(11000, car_mode="control").intents()["battery"]["intent"] == "normal"


def test_sun_covering_the_car_still_normal():
    c = _ctl(3000, pv=5000, car_mode="control")
    c.ov.settings["car_not_battery"] = True
    assert c.intents()["battery"]["intent"] == "normal"
