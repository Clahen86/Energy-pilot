from energy_pilot import adapters
from energy_pilot.selftest import _limit


def _hold_value(profile, soc):
    ctx = _limit({"min_soc": 10, "max_power_w": 3000}, soc)
    rows = adapters.PROFILES[profile]["hold"]
    return [adapters.fill(v, ctx) for e, k, v in rows if "cut_off_soc" in e][0]


def test_hold_cut_off_above_level():
    assert str(_hold_value("luxpower", 50)) == "51"
    assert str(_hold_value("luxpython", 50)) == "51"
    assert str(_hold_value("luxpower", 95)) == "90"  # its cut-off goes to 90 (#172)


def test_hold_cut_off_at_most_90():
    assert str(_hold_value("luxpower", 100)) == "90"
