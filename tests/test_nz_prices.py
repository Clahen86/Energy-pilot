"""New Zealand: ecosmart's forecasts through its action, Warden's forecast rows."""
from datetime import datetime
from zoneinfo import ZoneInfo

from energy_pilot import detect, pricefeed


def test_nz_price_integrations_are_known():
    for p in ("ecosmart", "warden", "amberelectric"):
        assert p in detect.PRICE


def test_warden_forecast_rows_parse():
    tz = ZoneInfo("Pacific/Auckland")
    attrs = {"unit_of_measurement": "NZD/kWh", "prices": [
        {"trading_datetime": "2026-12-07T10:00:00+13:00", "price": 0.18},
        {"trading_datetime": "2026-12-07T11:00:00+13:00", "price": 0.25}]}
    out = pricefeed.parse(attrs, tz, datetime(2026, 12, 7, tzinfo=tz))
    assert sorted(out.values()) == [0.18, 0.25]
