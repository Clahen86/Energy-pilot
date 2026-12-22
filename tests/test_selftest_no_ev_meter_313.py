"""#313: a charger without any power sensor for the car - the start is seen on the meters (the house use jumps)."""

from energy_pilot.selftest import _expect_car, _used


def test_start_seen_on_the_meters_when_the_battery_covers_it():
    before = {"pv": 0, "grid": 0, "battery": -647, "grid_measured": True}
    after = {"pv": 0, "grid": 2779, "battery": -5000, "grid_measured": True, "ev": None}
    base = {"cloud": True, "kw": 3.7, "used0": _used(before)}
    assert _expect_car("start", after, base) is True and base["est"]
    # and the stop: the jump gone again
    assert _expect_car("stop", {**before, "ev": None}, base) is True


def test_nothing_happened_is_no_start():
    before = {"pv": 0, "grid": 0, "battery": -647, "grid_measured": True}
    base = {"cloud": True, "kw": 3.7, "used0": _used(before)}
    assert not _expect_car("start", {**before, "ev": None}, base)
