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
