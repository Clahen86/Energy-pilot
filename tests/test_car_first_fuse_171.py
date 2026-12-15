"""#171: under the import limit the battery's grid charging held the car back - with "Car first" the battery gives way."""

from energy_pilot.carspeed import decide

FLOW = {"plug": True, "pv": 0, "house": 1000, "battery": 9000, "grid": 10000, "ev": 0}
S = {"charger_kw": 11, "charger_phases": 3, "import_limit_kw": 16, "ev_follow_sun": False}


def test_default_the_car_fits_around_the_battery():
    d = decide(FLOW, S, True, False, 20, False)
    assert d["why"].endswith("+fuse") and d["current"] < 16


def test_car_first_takes_its_full_power():
    d = decide(FLOW, {**S, "style": "car_first"}, True, False, 20, False)
    assert d["charge"] and d["current"] == 16 and "fuse" not in d["why"]
