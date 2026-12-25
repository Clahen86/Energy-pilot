"""#349: an Emaldo whose battery power (a template: house - grid) reads -200 W all evening, idle or not. The hold step
saw the same -200 W and called it "no reaction" - a steady offset that was there before the step is a hold."""
from energy_pilot.selftest import _expect

F = {"battery": -200, "grid": 1100, "pv": 0}


def test_the_same_small_offset_as_before_is_a_hold():
    assert _expect("hold", F, {"battery": -200}) is True
    assert _expect("hold", F, {"battery": -1500}) is True  # discharging before, a trickle now: it held


def test_a_new_discharge_is_still_not_a_hold():
    assert _expect("hold", F, {"battery": 0}) is False  # it rested before and discharges now
    assert _expect("hold", {**F, "battery": -500}, {"battery": -500}) is False  # too much to be an offset
    assert _expect("hold", F, {}) is False  # nothing to compare with
