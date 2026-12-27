"""The car card's look (Standard / Garage) is a setting like the others: saved and read back."""
from types import SimpleNamespace

from energy_pilot.overview import Overview


def test_car_design_is_kept(tmp_path):
    o = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    o.save({"car_design": "garage"})
    again = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    assert again.settings.get("car_design") == "garage"


def test_car_colour_and_place_are_kept(tmp_path):
    o = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    o.save({"car_colour": "blue", "car_home": "device_tracker.bil", "cars": [{"id": "a", "name": "Bil", "colour": "red"}]})
    again = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    assert again.settings.get("car_colour") == "blue" and again.settings.get("car_home") == "device_tracker.bil"
    assert again.settings["cars"][0]["colour"] == "red"
