"""#119: tibber.get_prices gives every home on the account - the one the chosen sensor belongs to is used."""
from energy_pilot.engine import tibber_home

A = [{"start_time": "2026-12-11T03:00:00+01:00", "price": 0.30}]
B = [{"start_time": "2026-12-11T03:00:00+01:00", "price": 0.31}]


def test_the_sensors_home():
    homes = {"Vakantiehuis": B, "Brugstraat 4": A}
    assert tibber_home(homes, "sensor.brugstraat_4_electricity_price", "Brugstraat 4 Elektriciteitsprijs") is A


def test_one_home_or_no_match_takes_the_first():
    assert tibber_home({"Thuis": A}, "sensor.x", None) is A
    assert tibber_home({"Een": A, "Twee": B}, "sensor.price", "Price") is A
    assert tibber_home({}, "sensor.x", None) == []
