"""Feed-in at the market price (the Netherlands' dynamic deals): the raw price of each slot, plus the supplier's extra (#96)."""
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot.engine import Engine

TZ = ZoneInfo("Europe/Amsterdam")
OWN = [{"start": "2026-12-03T12:00:00+01:00", "price": 0.31, "spot": 0.081},
       {"start": "2026-12-03T13:00:00+01:00", "price": 0.29, "spot": 0.065}]


def _eng(settings, own=OWN, role=None):
    e = Engine.__new__(Engine)
    e.own_prices = own
    e.ov = SimpleNamespace(settings=settings, role=lambda r: role)
    return e


def test_follows_the_raw_market_price_with_the_extra():
    e = _eng({"sell": True, "sell_market": True, "sell_extra": 0.02, "sell_fee": 0.01})
    out = e.sell_prices()
    assert out[datetime(2026, 12, 3, 12, tzinfo=TZ)] == 0.091
    assert out[datetime(2026, 12, 3, 13, tzinfo=TZ)] == 0.075


def test_off_by_default():
    assert _eng({"sell": True}).market_sell() and not _eng({"sell": True}).ov.settings.get("sell_market")


def test_no_market_prices_falls_back():
    e = _eng({"sell": True, "sell_market": True, "sell_price": 0.07}, own=[{"start": "2026-12-03T12:00:00+01:00", "price": 0.31}])
    assert e.market_sell() == {}


def test_a_chosen_sensor_still_wins():
    e = _eng({"sell": True, "sell_market": True}, role="sensor.feed_in")
    e.ha = SimpleNamespace(states={})
    assert e.sell_prices() == {}  # the sensor's (missing here) - not the market
