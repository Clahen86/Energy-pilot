"""Where a car is, for the garage (#352): its own tracker on the device its level comes from, a hand pick, or not known."""
from energy_pilot import carhome

REG = {
    "sensor.tesla_battery_level": {"platform": "tesla_fleet", "device_id": "car1"},
    "device_tracker.tesla_location": {"platform": "tesla_fleet", "device_id": "car1"},
    "sensor.id3_battery": {"platform": "volkswagencarnet", "device_id": "car2"},
    "binary_sensor.id3_at_home": {"platform": "volkswagencarnet", "device_id": "car2"},
    "sensor.polestar_soc": {"platform": "polestar", "device_id": "car3"},
}
STATES = {
    "device_tracker.tesla_location": {"state": "home"},
    "binary_sensor.id3_at_home": {"state": "off", "attributes": {"friendly_name": "ID.3 at home"}},
    "sensor.polestar_soc": {"state": "42"},
    "person.mor": {"state": "not_home", "attributes": {"friendly_name": "Mor"}},
}


def test_found_on_the_cars_own_device():
    assert carhome.find("sensor.tesla_battery_level", REG, STATES) == "device_tracker.tesla_location"
    assert carhome.find("sensor.id3_battery", REG, STATES) == "binary_sensor.id3_at_home"
    assert carhome.find("sensor.polestar_soc", REG, STATES) is None


def test_home_away_unknown():
    assert carhome.is_home("device_tracker.tesla_location", STATES) is True
    assert carhome.is_home("binary_sensor.id3_at_home", STATES) is False
    assert carhome.is_home("device_tracker.gone", {"device_tracker.gone": {"state": "unavailable"}}) is None
    assert carhome.is_home("device_tracker.x", {"device_tracker.x": {"state": "Arbejde"}}) is False  # another zone
    assert carhome.is_home(None, STATES) is None


def test_view_with_hand_pick_and_colour():
    settings = {"cars": [{"id": "a", "name": "Tesla", "soc": "sensor.tesla_battery_level", "colour": "red"},
                         {"id": "b", "name": "ID.3", "soc": "sensor.id3_battery", "colour": "pink"},
                         {"id": "c", "name": "Polestar", "soc": "sensor.polestar_soc", "home": "person.mor"}]}
    v = {c["id"]: c for c in carhome.view(settings, REG, STATES)}
    assert v["a"]["home"] is True and v["a"]["colour"] == "red"
    assert v["b"]["home"] is False and v["b"]["colour"] == "white"  # (a colour not on the palette: white)
    assert v["c"]["home"] is False  # picked by hand


def test_options_trackers_first():
    opts = carhome.options(REG, STATES)
    assert opts[0]["entity_id"].startswith("device_tracker.") and any(o["entity_id"] == "person.mor" for o in opts)


def test_a_car_not_in_a_charger_has_its_own_level_412():
    """#412: the second car (not plugged in) showed "–" though its level sensor said 76 %."""
    settings = {"cars": [{"id": "a", "name": "508", "soc": "sensor.car_a_battery"},
                         {"id": "b", "name": "E-car", "soc": "sensor.car_b_battery"},
                         {"id": "c", "name": "No level"}]}
    states = {"sensor.car_a_battery": {"state": "100"}, "sensor.car_b_battery": {"state": "76"}}
    v = {c["id"]: c for c in carhome.view(settings, {}, states)}
    assert v["b"]["soc"] == 76 and v["a"]["soc"] == 100 and v["c"]["soc"] is None
    assert carhome.level("sensor.x", {"sensor.x": {"state": "unavailable"}}) is None
