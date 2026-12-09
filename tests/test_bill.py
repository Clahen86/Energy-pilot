"""The bill card: the grid company found from the price, and the month's bill from what is really known."""

import random
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot.gridco import GridCompany, tso_month
from energy_pilot.web import _bill

TZ = ZoneInfo("Europe/Copenhagen")
A = [0.1] * 6 + [0.3] * 11 + [0.9] * 4 + [0.3] * 3  # night low, day mid, 17-21 dear
B = [0.1] * 6 + [0.3] * 11 + [0.6] * 4 + [0.3] * 3  # the same shape, lower peak


def _rec(gln, name, p, note="Nettarif C"):
    return {"gln": gln, "name": name, "code": "C", "note": note, "from": "2026-01-01T00:00:00", "to": None, "p": p}


def _prices(tariff, days=20, noise=0.01):
    rnd = random.Random(1)
    end = datetime(2026, 12, 6, tzinfo=TZ)
    hist, spot = {}, {}
    t = end - timedelta(days=days)
    while t < end:
        s = 0.5 + rnd.random()
        spot[t.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H")] = s
        hist[t.strftime("%Y-%m-%dT%H")] = 1.25 * s + 1.25 * (tariff[t.hour] if tariff else 0.2) + 0.6 + rnd.uniform(-noise, noise)
        t += timedelta(hours=1)
    return hist, spot, end


def _gc(tmp_path):
    g = GridCompany(tmp_path)
    g.c["d03"] = [_rec("1", "Cerius A/S", A), _rec("2", "Radius Elnet A/S", B)]
    g.c["d01"] = [_rec("1", "Cerius A/S", 48.0, "Net abo C forbrug"), _rec("1", "Cerius A/S", 49.28, "Net abo C egenproducent")]
    return g


def test_finds_the_company_from_the_price(tmp_path):
    g = _gc(tmp_path)
    r = g.detect(*_prices(A)[:2], TZ, _prices(A)[2])
    assert r["best"]["name"] == "Cerius A/S" and r["sure"]
    assert g.subscription("1", True, datetime(2026, 12, 6))["kr"] == round(49.28 * 1.25, 2)
    assert g.subscription("1", False, datetime(2026, 12, 6))["kr"] == 60.0


def test_too_few_days_or_no_tariff_in_the_price(tmp_path):
    g = _gc(tmp_path)
    hist, spot, end = _prices(A, days=5)
    assert g.detect(hist, spot, TZ, end).get("best") is None
    hist, spot, end = _prices(None)  # a flat price: no grid tariff in it
    assert g.detect(hist, spot, TZ, end).get("none")


def test_same_tariff_twice_is_not_sure(tmp_path):
    g = _gc(tmp_path)
    g.c["d03"].append(_rec("3", "Twin Net", A))
    r = g.detect(*_prices(A)[:2], TZ, _prices(A)[2])
    assert r["best"]["gln"] in ("1", "3") and not r["sure"]


def test_bill_adds_up(tmp_path):
    g = _gc(tmp_path)
    g.c["found"] = {"best": {"gln": "1", "name": "Cerius A/S"}, "sure": True}
    led = {"month_from": "2026-12-01", "month_cost": 300.0, "month_paid": 320.0, "month_earned": 20.0, "month_kwh": 100.0, "month_split": True}
    tf = SimpleNamespace(offers=lambda: [{"id": "d", "supplier": "Vindstød A/S", "monthly": 39.0, "parts": [[0, 24, 0.49]]}], c={})
    ov = SimpleNamespace(tariffs=tf, gridco=g, settings={"tariff_current": "d"}, role=lambda r: "x" if r == "pv_power" else None)
    now = datetime(2026, 12, 11, tzinfo=TZ)  # 10 days of 31
    b = _bill(ov, led, now, "DK")
    fixed = 39.0 + round(49.28 * 1.25, 2) + tso_month(2026)
    assert b["fixed"] == round(fixed, 2) and b["markup"] == 49.0 and not b["missing"]
    assert b["so_far"] == round(300 + fixed * 10 / 31, 2)
    assert b["whole"] == round(300 / 10 * 31 + fixed, 2)
    # no deal chosen and the company not known: said, not guessed
    ov.settings = {}
    g.c["found"] = {"best": {"gln": "1", "name": "Cerius A/S"}, "sure": False}
    b = _bill(ov, led, now, "DK")
    assert "grid" in b["missing"] and "supplier" in b["missing"] and b["ask"]["best"]["gln"] == "1"


def test_ledger_keeps_bought_and_sold_apart(tmp_path):
    from energy_pilot.ledger import Ledger
    from test_ledger import T, run
    led = Ledger(tmp_path)
    run(led, [{"battery": 0, "pv": 0, "house": 1000, "soc": 50}] * 60, -0.5)  # buying at a negative price: still bought
    run(led, [{"battery": 0, "pv": 3000, "house": 1000, "soc": 50}] * 60, 2.0, sell=0.4)  # selling 2 kW for an hour
    s = led.summary(T)
    assert s["month_split"] and round(s["month_paid"], 2) == -0.5 and round(s["month_earned"], 2) == 0.8
    assert round(s["month_paid"] - s["month_earned"], 2) == round(s["month_cost"], 2)


def test_own_fixed_costs_a_day_outside_denmark():
    """#145: Dutch transport costs are a fixed sum a day - the owner's own figure, which may be negative (tax rebate)."""
    led = {"month_from": "2026-12-01", "month_cost": 50.0, "month_kwh": 100.0}
    ov = SimpleNamespace(settings={"bill_fixed_day": -0.4}, role=lambda r: None)
    now = datetime(2026, 12, 11, tzinfo=TZ)
    b = _bill(ov, led, now, "NL")
    assert b["own_ok"] and b["own_day"] == -0.4
    assert b["fixed"] == round(-0.4 * 31, 2) and "supplier" not in b["missing"]
    ov.settings = {}
    b = _bill(ov, led, now, "NL")
    assert b["own_ok"] and b["own_day"] is None and b["fixed"] == 0
    ov.settings = {"bill_fixed_day": 2.0}
    assert not _bill(ov, led, now, "DK")["own_ok"]  # Denmark: fetched by itself
