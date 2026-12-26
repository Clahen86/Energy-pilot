"""#358: a template sensor's export price "6.72 p" was read as no price - the plan counted 0 for selling and never sold."""
from types import SimpleNamespace

from energy_pilot.checks import sell_unreadable
from energy_pilot.pricefeed import state_price


def test_text_prices():
    assert state_price("6.72 p") == 0.0672
    assert state_price("12,5 ct/kWh") == 0.125
    assert state_price("0.0672") == 0.0672
    assert state_price("£0.15") == 0.15
    assert state_price("0.30 EUR/kWh") == 0.30
    assert state_price("85 øre") == 0.85
    assert state_price(0.2) == 0.2
    assert state_price("unknown") is None and state_price("about 7p") is None and state_price(True) is None


def _eng(state):
    states = {"sensor.x": {"state": state, "attributes": {"friendly_name": "Export"}}}
    return SimpleNamespace(ov=SimpleNamespace(role=lambda n: "sensor.x"), ha=SimpleNamespace(states=states))


def test_unreadable_said():
    assert sell_unreadable(_eng("about 7p"))[0]["key"] == "sell_unreadable"
    assert sell_unreadable(_eng("6.72 p")) == []
    assert sell_unreadable(_eng("unavailable")) == []
