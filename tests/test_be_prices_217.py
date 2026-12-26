"""Belgian prices (be_electricity_prices): the all-in price and the feed-in credit are read from today/tomorrow (#217)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.pricefeed import parse

TZ = ZoneInfo("Europe/Brussels")
DAY0 = datetime(2026, 12, 26, tzinfo=TZ)


def _rows(n, step, f):
    return [f((DAY0 + i * step).isoformat(), i) for i in range(n)]


def test_all_in_not_parts():
    attrs = {"unit_of_measurement": "EUR/kWh",
             "today": _rows(24, timedelta(hours=1), lambda t, i: {"start": t, "energy": 0.1, "network": 0.08, "taxes": 0.05, "all_in": 0.25 + i / 100}),
             "tomorrow": []}
    out = parse(attrs, TZ, DAY0)
    assert len(out) == 24
    assert abs(out[DAY0] - 0.25) < 1e-9
    assert abs(out[DAY0 + timedelta(hours=5)] - 0.30) < 1e-9


def test_quarters_and_injection():
    attrs = {"unit_of_measurement": "EUR/kWh",
             "today": _rows(96, timedelta(minutes=15), lambda t, i: {"start": t, "injection": 0.02}),
             "tomorrow": _rows(96, timedelta(minutes=15), lambda t, i: {"start": (datetime.fromisoformat(t) + timedelta(days=1)).isoformat(), "injection": 0.03})}
    out = parse(attrs, TZ, DAY0)
    assert len(out) == 192
    assert out[DAY0 + timedelta(days=1, minutes=15)] == 0.03
