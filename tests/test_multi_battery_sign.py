"""#117: a second battery whose "+" is discharging - turned by hand, or found from its own level."""
from energy_pilot import batteries


def test_chosen_or_found_direction():
    st = {"sensor.b2_power": {"state": "1000"}, "sensor.b2_soc": {"state": "40"}}
    b = {"power": "sensor.b2_power", "soc": "sensor.b2_soc", "kwh": 10}
    assert batteries.read(st, b)["power"] == 1000
    assert batteries.read(st, b, found=-1)["power"] == -1000
    assert batteries.read(st, {**b, "sign": 1}, found=-1)["power"] == 1000  # the owner's choice wins


def test_found_from_its_own_level():
    votes, prev = {}, {}
    soc = 50.0
    for _ in range(4):  # "+1000 W" while the level falls: + is discharging
        batteries.watch_sign(votes, prev, "sensor.b2_power", 1000, soc)
        soc -= 1.2
        batteries.watch_sign(votes, prev, "sensor.b2_power", 1000, soc)
    assert batteries.sign_found(votes["sensor.b2_power"]) == -1
    assert batteries.sign_found({"same": 1, "opposite": 1}) is None


def test_marstek_profile_starts_with_charging_as_minus():
    """#140: three Marstek homes found the battery power counts charging as minus - new homes start with it."""
    from types import SimpleNamespace

    from energy_pilot.overview import Overview

    ov = Overview.__new__(Overview)
    ov.settings, ov.engine = {}, SimpleNamespace(sign_found=lambda: None)
    ov.battery_pair = lambda: None
    ov.controller = SimpleNamespace(profile_key=lambda part="battery": "marstek_venus")
    assert ov.battery_sign() == -1
    ov.engine = SimpleNamespace(sign_found=lambda: 1)  # the home's own learning wins
    assert ov.battery_sign() == 1
    ov.settings = {"battery_sign": 1}  # and the user's choice
    ov.engine = SimpleNamespace(sign_found=lambda: None)
    assert ov.battery_sign() == 1
    ov.settings, ov.controller = {}, SimpleNamespace(profile_key=lambda part="battery": "growatt_server")
    assert ov.battery_sign() == 1
