"""#171: under the import limit the battery's grid charging held the car back - with "Car first" the battery gives way."""

from energy_pilot.carspeed import decide

FLOW = {"plug": True, "pv": 0, "house": 1000, "battery": 9000, "grid": 10000, "ev": 0}
S = {"charger_kw": 11, "charger_phases": 3, "import_limit_kw": 16, "ev_follow_sun": False}


def test_default_planned_the_battery_gives_way_too_241():
    d = decide(FLOW, S, True, False, 20, False)  # the car's planned hours: the battery's grid charging gives way (#241)
    assert d["charge"] and d["current"] == 16 and "fuse" not in d["why"]


def test_car_first_takes_its_full_power():
    d = decide(FLOW, {**S, "style": "car_first"}, True, False, 20, False)
    assert d["charge"] and d["current"] == 16 and "fuse" not in d["why"]
