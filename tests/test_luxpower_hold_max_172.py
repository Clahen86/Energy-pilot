"""#172: Luxpower refused an on-grid cut-off of 97 - the hold never writes above 90."""
from energy_pilot import adapters


def test_hold_capped_at_90():
    assert adapters.fill("{hold_soc_90}", {"soc": 95}) == 90
    assert adapters.fill("{hold_soc_90}", {"soc": 50}) == 51
    assert adapters.fill("{hold_soc}", {"soc": 95}) == 96


def test_luxpower_family_hold_max():
    for k in ("luxpower", "luxpython", "eg4_web_monitor"):
        p = adapters.PROFILES[k]
        assert p["hold_max"] == 90 and any(st[2] == "{hold_soc_90}" for st in p["hold"])
