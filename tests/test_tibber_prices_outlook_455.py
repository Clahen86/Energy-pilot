"""#455: the HACS integration Tibber Prices keeps its coming prices in "outlook_quarters", in cents. They weren't read, so
the plan ran on Energy Pilot's own spot prices plus the surcharge typed in - 2.6 cents too high all day."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import pricefeed
from energy_pilot.overview import Overview

TZ = ZoneInfo("Europe/Amsterdam")
DAY = datetime(2027, 1, 1, tzinfo=TZ)
E = "sensor.home_current_electricity_price"
# a real house's 200 quarters, from 22:00 two days before
Q = [30.74, 28.95, 28.31, 25.88, 27.73, 25.9, 25.67, 24.32, 27.48, 25.99, 25.55, 23.94, 25.68, 24.14, 23.56, 22.76, 23.72, 23.08, 22.43, 21.64,
     22.53, 22.32, 22.1, 22.01, 22.34, 22.23, 22.14, 22.28, 22.23, 22.54, 22.35, 23.02, 22.8, 23.45, 23.2, 23.86, 23.25, 23.69, 25.21, 25.78,
     25.56, 25.76, 25.45, 25.68, 26.25, 26.03, 26.38, 26.2, 26.69, 26.75, 25.74, 24.57, 25.35, 24.27, 23.51, 23.4, 24.03, 23.85, 23.97, 24.16,
     23.75, 23.83, 23.71, 23.3, 22.94, 23.23, 23.18, 23.47, 23, 23.8, 24.34, 25.76, 24.84, 25.45, 26.47, 26.34, 25.67, 25.68, 25.53, 26.43,
     25.59, 25.7, 26.14, 26.47, 26.33, 26.22, 26.13, 25.67, 25.67, 25.54, 25.42, 24.46, 24.36, 23.85, 23.75, 23.15, 24.06, 23.36, 23.25, 22.96,
     22.85, 23.6, 24.49, 24.13, 22.83, 22.55, 21.9, 21.7, 22.8, 22.48, 22.31, 22.3, 22.62, 22.21, 21.23, 20.33, 21.2, 20.23, 19.57, 18.88,
     19.23, 19.2, 18.54, 18.08, 18.94, 18.65, 18.59, 18.33, 18.35, 18.59, 18.8, 18.81, 18.79, 18.6, 18.75, 18.43, 19.58, 19.28, 18.58, 18.03,
     19.46, 17.94, 18.39, 18.33, 18.63, 18.69, 17.94, 18.14, 17.69, 17.85, 18.6, 20.39, 19.66, 21.42, 20.62, 20.45, 17.86, 17.97, 18.61, 20.91,
     20.23, 22.23, 24.03, 25.65, 24.57, 25.47, 27.65, 28.65, 27.33, 27.48, 27.38, 27.45, 27.68, 27.26, 27.19, 27.37, 26.75, 26.69, 25.48, 25.19,
     25.36, 25.3, 25.2, 24.5, 25.41, 24.57, 23.68, 23.5, 23.75, 22.83, 22.85, 22.81, 24.17, 24.03, 24.67, 24.23, 24.36, 23.36, 23.19, 22.77]


def _attrs(prices=Q, start="2026-12-30T22:00:00+01:00", display="subunit"):
    return {"unit_of_measurement": "ct/kWh" if display == "subunit" else "€/kWh",
            "outlook_units": {"display": display, "base": "€/kWh", "subunit": "ct/kWh"},
            "outlook_hours": [{"start": "2027-01-01T00:00:00+01:00", "price_mean": 22.25}],
            "outlook_quarters": {"start": start, "minutes": 15, "prices": prices}}


def _overview(attrs, tmp_path, state="17.85"):
    return Overview(SimpleNamespace(states={E: {"state": state, "attributes": attrs}}, config={"time_zone": "Europe/Amsterdam"}), tmp_path)


def test_every_quarter_of_today_and_none_before():
    got = pricefeed.parse(_attrs(), TZ, DAY)
    assert len(got) == 96 and min(got) == DAY
    assert got[DAY + timedelta(hours=11)] == 17.69 and got[DAY + timedelta(hours=11, minutes=15)] == 17.85
    assert got[DAY + timedelta(hours=23, minutes=45)] == Q[-1]


def test_his_own_prices_win_over_the_spot_prices(monkeypatch):
    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 1, 11, 20, tzinfo=tz)
    monkeypatch.setattr(pricefeed, "datetime", Now)
    own = [{"start": (DAY + timedelta(hours=h)).isoformat(), "price": 0.212} for h in range(48)]
    states = {E: {"state": "17.85", "attributes": _attrs()}}
    got, _info = pricefeed.collect(states, E, own, TZ, scale=0.01)
    assert got[DAY + timedelta(hours=11, minutes=15)] == 0.1785
    assert pricefeed.now_price(states, E, TZ, 0.01) == 0.1785
    assert 0.1 < got[DAY + timedelta(hours=30)] < 0.4  # tomorrow isn't out: filled, at his level


def test_tomorrow_is_read_when_it_is_out():
    got = pricefeed.parse(_attrs(Q + [20.0] * 96), TZ, DAY)
    assert len(got) == 192 and got[DAY + timedelta(hours=47, minutes=45)] == 20.0


def test_cents_are_known_from_the_sensor(tmp_path):
    for attrs, scale in ((_attrs(), 0.01), (_attrs(display="base"), 1.0), ({"unit_of_measurement": "ct/kWh"}, 1.0)):
        o = _overview(attrs, tmp_path)
        o.role = lambda r: E
        assert o.price_scale() == scale
    o = _overview(_attrs(), tmp_path)
    o.role = lambda r: None  # no price sensor
    assert o.price_scale() == 1.0


def test_odd_values_are_left_out():
    got = pricefeed.parse(_attrs([1.0, None, "x", float("nan"), 2.0], "2027-01-01T00:00:00+01:00"), TZ, DAY)
    assert list(got.values()) == [1.0, 2.0] and max(got) == DAY + timedelta(hours=1)
    for bad in (None, [], {"start": "?", "prices": [1]}, {"start": "2027-01-01T00:00:00+01:00", "minutes": 0, "prices": [1]}):
        assert pricefeed.parse({"outlook_quarters": bad}, TZ, DAY) == {}
