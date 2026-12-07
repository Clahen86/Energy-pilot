"""#126: a hold hour's tiny rate (250 W) made the battery test charge too little to see."""
from energy_pilot import selftest


def test_hold_rate_does_not_shrink_test_power():
    out = selftest._limit({**selftest._ctx_defaults(), "power_w": 250, "max_charge_w": 15000, "export_w": 0}, 5)
    assert out["power_w"] == 1000 and out["power_kw"] == 1.0
    assert out["export_w"] == 800


def test_small_battery_cap_respected():
    out = selftest._limit({**selftest._ctx_defaults(), "power_w": 250, "max_charge_w": 600}, 50)
    assert out["power_w"] == 600
