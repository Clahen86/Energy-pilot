"""#184: a Deye at its SOC target gives a trickle (160 W of a 2 kW house) - that is a hold, not a failure."""
from energy_pilot.selftest import _expect


def test_trickle_under_a_tenth_is_hold():
    assert _expect("hold", {"battery": -160, "grid": 1984, "pv": 0}, {}) is True


def test_real_discharge_is_not_hold():
    assert _expect("hold", {"battery": -1500, "grid": 500, "pv": 0}, {}) is False
    assert _expect("hold", {"battery": -200, "grid": 100, "pv": 0}, {}) is False
