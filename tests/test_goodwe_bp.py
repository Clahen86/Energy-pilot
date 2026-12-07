"""#120: the older GoodWe BP family can't charge from the grid through the GoodWe library yet."""
from energy_pilot.control import Controller


def _ctl(key, model):
    c = Controller.__new__(Controller)
    c.profile_key = lambda part="battery": key
    c.model = model
    return c


def test_a_bp_cant_charge_from_the_grid():
    assert _ctl("goodwe", "GW5000S-BP GoodWe Battery").no_grid_charge() is True
    assert _ctl("goodwe", "GW10K-ET").no_grid_charge() is False
    assert _ctl("ecoflow", None).no_grid_charge() is True  # its profile says so, as before
