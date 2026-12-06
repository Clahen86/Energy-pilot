"""Deye via ESPHome: "Solar sell" off stops selling at a negative price (#109)."""
from types import SimpleNamespace

from energy_pilot import curtail


def test_solar_sell_switch_can_be_picked():
    st = {"switch.sun12k_solar_sell": {"state": "on", "attributes": {"friendly_name": "sun12k Solar sell"}}}
    assert [c["entity_id"] for c in curtail.candidates(st)] == ["switch.sun12k_solar_sell"]


def test_deye_esphome_suggests_solar_sell_off():
    st = {"switch.sun12k_solar_sell": {"state": "on"}, "number.sun12k_max_solar_sell_power": {"state": "9000"}}
    c = curtail.Curtail(SimpleNamespace(states=st), SimpleNamespace(settings={}), SimpleNamespace(profile_key=lambda _p: "deye_esphome"))
    assert c.suggest()["entity"] == "switch.sun12k_solar_sell" and c.suggest()["value"] == "off"
