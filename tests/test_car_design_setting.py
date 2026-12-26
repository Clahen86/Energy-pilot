"""The car card's look (Standard / Garage) is a setting like the others: saved and read back."""
from types import SimpleNamespace

from energy_pilot.overview import Overview


def test_car_design_is_kept(tmp_path):
    o = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    o.save({"car_design": "garage"})
    again = Overview(SimpleNamespace(states={}, config={}), tmp_path)
    assert again.settings.get("car_design") == "garage"
