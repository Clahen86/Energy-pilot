"""A Danish sale deal through Strømligning (Energi Fyn Produktion) brings its own prices: no "no sale price" notice."""
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import checks
from energy_pilot.engine import Battery

T = datetime(2026, 12, 20, 8, tzinfo=ZoneInfo("Europe/Copenhagen"))


def eng(sell_prices):
    ov = SimpleNamespace(settings={"sell": True, "sl_sell": "energi-fyn_produktion"}, flow=lambda: {"soc": 50}, role=lambda r: None)
    return SimpleNamespace(ov=ov, batt_learn=SimpleNamespace(capacity=lambda: None), ev_detected=None,
                           grid_peak=SimpleNamespace(kw=lambda: None), market_spot=lambda: {T: 0.9},
                           sell_prices=lambda: sell_prices)


def keys(e):
    return [c["key"] for c in checks.run(e, [], Battery(capacity_kwh=10), None, 0.0)]


def test_a_sale_deal_with_prices_is_a_sale_price():
    assert "sell_market_suggest" not in keys(eng({T: 1.08}))


def test_still_said_when_the_deal_gives_nothing():
    assert "sell_market_suggest" in keys(eng({}))
