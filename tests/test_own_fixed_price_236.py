"""The user's own fixed contract in the comparison (#236): fixed with the battery, hourly with the battery only on
the sun, hourly with Energy Pilot - each billed for what it buys and sells."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery
from energy_pilot.tariffs import compare, own_fixed
from energy_pilot.whatif import Hourly
from energy_pilot.web import RANGES, clean_settings

TZ = ZoneInfo("Europe/Vienna")


def _history(tmp_path, days=8, sell=0.08):
    h = Hourly(tmp_path / "h.json")
    t0 = datetime(2026, 11, 1, 0, tzinfo=TZ)
    for d in range(days):
        for hr in range(24):
            t = t0 + timedelta(days=d, hours=hr)
            price = 0.40 if 17 <= hr < 21 else 0.15 if 1 <= hr < 5 else 0.25
            for _ in range(3):
                h.add(t, 1500 if 17 <= hr < 22 else 400, 4000 if 10 <= hr < 15 else 0, price, sell)
    return h.days("2026-11-09")


def test_own_fixed_read_from_settings():
    assert own_fixed({}) is None and own_fixed({"tariff_own_price": ""}) is None and own_fixed({"tariff_own_price": None}) is None
    assert own_fixed({"tariff_own_price": "0"}) is None and own_fixed({"tariff_own_price": "abc"}) is None
    assert own_fixed({"tariff_own_price": "0,22", "tariff_own_monthly": "4,5"}) == {"price": 0.22, "monthly": 4.5}
    assert own_fixed({"tariff_own_price": 0.3, "tariff_own_monthly": ""}) == {"price": 0.3, "monthly": 0.0}


def test_settings_allowed_and_kept_in_range():
    assert "tariff_own_price" in RANGES and "tariff_own_monthly" in RANGES
    assert clean_settings({"tariff_own_price": "-1", "tariff_own_monthly": "12,5"}) == {"tariff_own_price": 0, "tariff_own_monthly": 12.5}
    assert clean_settings({"tariff_own_price": ""}) == {"tariff_own_price": ""}  # emptied: back to the average


def test_whitelisted_in_overview():
    import inspect

    from energy_pilot import overview

    src = inspect.getsource(overview.Overview.save)
    assert '"tariff_own_price"' in src and '"tariff_own_monthly"' in src


def test_empty_keeps_todays_comparison(tmp_path):
    days = _history(tmp_path)
    b = Battery(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, grid_charge=True)
    r = compare(days, b, TZ, [], {}, None)
    assert r["mode"] == "flat" and {"hourly", "fixed", "flat_price"} <= set(r)
    assert compare(days, b, TZ, [], {}, None, own=None) == r


def test_three_lines_with_own_price(tmp_path):
    days = _history(tmp_path)
    b = Battery(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, grid_charge=True)
    r = compare(days, b, TZ, [], {}, None, own={"price": 0.26, "monthly": 0.0})
    assert r["mode"] == "own" and r["days"] == 8 and r["own_price"] == 0.26
    # Energy Pilot on the hourly price beats the battery that just stores the sun on the same price
    assert r["hourly"] < r["plain"]
    # the year: the same per day, over 365
    assert abs(r["year"]["hourly"] - r["hourly"] * 365 / 30) <= 7 and abs(r["year"]["own"] - r["own"] * 365 / 30) <= 7  # (the month is rounded)
    # the fixed contract's fee is added per month
    fee = compare(days, b, TZ, [], {}, None, own={"price": 0.26, "monthly": 9.0})
    assert fee["own"] == r["own"] + 9 and fee["hourly"] == r["hourly"] and fee["own_monthly"] == 9.0
    # a dearer fixed price costs more
    assert compare(days, b, TZ, [], {}, None, own={"price": 0.35, "monthly": 0.0})["own"] > r["own"]


def test_feed_in_counted(tmp_path):
    b = Battery(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, grid_charge=True)
    own = {"price": 0.26, "monthly": 0.0}
    low = compare(_history(tmp_path / "a", sell=0.0) if (tmp_path / "a").mkdir() is None else None, b, TZ, [], {}, None, own=own)
    high = compare(_history(tmp_path / "b", sell=0.10) if (tmp_path / "b").mkdir() is None else None, b, TZ, [], {}, None, own=own)
    for k in ("own", "plain", "hourly"):
        assert high[k] < low[k]  # the sun sold is earned in all three


def test_no_battery(tmp_path):
    days = _history(tmp_path)
    r = compare(days, None, TZ, [], {}, None, own={"price": 0.26, "monthly": 0.0})
    assert r["mode"] == "own" and r["plain"] == r["hourly"]  # nothing to steer


def test_deals_countries_ignore_own(tmp_path):
    days = _history(tmp_path)
    b = Battery(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, grid_charge=True)
    rates = {"AGILE": {"name": "Agile", "rates": {}, "standing": 0.5}}
    # deals known (here an empty UK list that can't be priced): the own price is not used - never mode "own"
    r = compare(days, b, TZ, [], {}, None, rates, own={"price": 0.26, "monthly": 0.0})
    assert r is None or r.get("mode") != "own"
