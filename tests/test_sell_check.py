"""#85: a feed-in price sensor that is really the buy price, and one that only shows the price now."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import checks
from energy_pilot.engine import Hour

T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _eng(sell_now_only=False):
    return SimpleNamespace(ov=SimpleNamespace(role=lambda r: "sensor.pun_prezzo_zonale" if r == "sell_price" else None),
                           sell_now_only=sell_now_only)


def test_a_feed_in_price_as_high_as_buying_is_flagged():
    hours = [Hour(T0 + timedelta(hours=i), 0.25 + 0.01 * (i % 5), 0.29, 0.5, 0.0) for i in range(24)]
    out = checks.sell_price_check(_eng(), hours)
    assert out[0]["key"] == "sell_high" and out[0]["fix"] == {"roles": {"sell_price": ""}}


def test_a_normal_feed_in_price_is_not():
    hours = [Hour(T0 + timedelta(hours=i), 0.3, 0.1, 0.5, 0.0) for i in range(24)]
    assert checks.sell_price_check(_eng(), hours) == []
    assert checks.sell_price_check(_eng(True), hours)[0]["key"] == "sell_now_only"
