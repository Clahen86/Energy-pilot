"""Settings say what "Automatic" uses for the feed-in price when no sell price sensor is found (#444)."""
from types import SimpleNamespace

from energy_pilot.engine import Engine

OWN = [{"start": "2026-12-03T12:00:00+01:00", "price": 0.31, "spot": 0.081}]


def _eng(settings, role=None, own=OWN):
    e = Engine.__new__(Engine)
    e.own_prices = own
    e.ov = SimpleNamespace(settings=settings, role=lambda r: role)
    e.ha = SimpleNamespace(config={"country": "NL"}, states={})
    return e


def test_sensor_wins():
    assert _eng({"sell": True, "sell_market": True}, role="sensor.feed_in").sell_source() == "sensor"


def test_market_when_it_follows_the_market():
    assert _eng({"sell": True, "sell_market": True}).sell_source() == "market"


def test_fixed_without_market_prices_or_toggle():
    assert _eng({"sell": True}).sell_source() == "fixed"
    assert _eng({"sell": True, "sell_market": True}, own=[]).sell_source() == "fixed"


def test_stromligning_deal():
    e = _eng({"sell": True, "sl_sell": "x"})
    e.sl_sell = {"t": 0.5}
    assert e.sell_source() == "stromligning"


def test_off_when_not_selling():
    assert _eng({}).sell_source() == "none"
