"""#457: Zonneplan's feed-in sensor has only the price now; every quarter's is "return_price" in the buying price's list."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot.engine import Engine
from energy_pilot.pricefeed import feed_in_beside

TZ = ZoneInfo("Europe/Amsterdam")


def _states(cur, t0, key="return_price"):
    fc = [{"start_date": (t0 + timedelta(minutes=15 * i)).isoformat(), "price_tax_included": {"amount": 2000000 + i}, key: round(0.05 + i * 0.01, 5)}
          for i in range(-4, 40)]
    return {"sensor.buy": {"state": "0.2", "attributes": {"forecast": fc}}, "sensor.sell": {"state": str(cur), "attributes": {"next_quarter": 0.06}}}


def _slot():
    now = datetime.now(TZ)
    return now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)


def test_each_quarter_has_its_own_feed_in_price():
    t0 = _slot()
    e = Engine.__new__(Engine)
    e.ha = SimpleNamespace(states=_states(0.05, t0), config={"time_zone": "Europe/Amsterdam"})
    e.ov = SimpleNamespace(role={"price": "sensor.buy", "sell_price": "sensor.sell"}.get, settings={"sell": True})
    got = e.sell_prices()
    at = {k.timestamp(): v for k, v in got.items()}
    assert at[(t0 + timedelta(hours=2)).timestamp()] == 0.13 and len(got) > 30
    assert e.sell_now_only is False


def test_only_when_it_is_the_same_price():
    t0 = _slot()
    at = t0 + timedelta(minutes=5)
    assert feed_in_beside(_states(0.05, t0), "sensor.buy", 0.05, TZ, at)
    assert feed_in_beside(_states(0.05, t0), "sensor.buy", 0.04, TZ, at), "the sensor is a moment behind"
    assert not feed_in_beside(_states(0.05, t0), "sensor.buy", 0.09, TZ, at)
    assert not feed_in_beside(_states(0.05, t0, "other"), "sensor.buy", 0.05, TZ, at)
    assert not feed_in_beside({}, None, 0.05, TZ, at)
    assert not feed_in_beside(_states(0.05, t0), "sensor.buy", 0.44, TZ, t0 + timedelta(days=2))
