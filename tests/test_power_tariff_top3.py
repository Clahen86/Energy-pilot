"""Power tariff with the average of the three highest days (Sweden, Norway): a new day that pushes into the top three
is priced, even when it stays under the average; and the user's high-tariff hours can be covered from the battery."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.engine import Battery, Hour, plan_battery
from energy_pilot.powertariff import MonthPeak, top_n_rise

TZ = ZoneInfo("Europe/Stockholm")


def test_top_n_rise():
    known = {"01": 5.0, "02": 5.0, "03": 3.0}  # average 4.33, the third 3.0
    assert top_n_rise(known, {"04": 4.0}, 3, 2.0) == round((5 + 5 + 4) / 3 - 13 / 3, 10) or abs(top_n_rise(known, {"04": 4.0}, 3, 2.0) - 1 / 3) < 1e-9
    assert top_n_rise(known, {"04": 2.5}, 3, 2.0) == 0.0  # below the third: free
    assert top_n_rise(known, {"03": 2.0}, 3, 2.0) == 0.0  # a day already counted, lower: free
    assert abs(top_n_rise({}, {"01": 3.0}, 3, 2.0) - 1 / 3) < 1e-9  # unknown days count at the guide


def test_threshold_is_the_third_highest():
    mp = MonthPeak({"month_peak": {"month": "2026-12", "peaks": {"01": 5.0, "02": 5.0, "03": 3.0}, "last_level": 2.0}})
    assert mp.threshold(3) == 3.0 and mp.limit(3) == 4.33


def _bat(**kw):
    base = dict(capacity_kwh=10, max_charge_kw=5, max_discharge_kw=5, min_soc=0, efficiency=1.0,
                peak_kw=3.0, peak_price=60.0 / 3, peak_days=(("01", 5.0), ("02", 5.0), ("03", 3.0)), peak_n=3,
                peak_month="2026-12", peak_guide=2.0)
    base.update(kw)
    return Battery(**base)


def test_a_day_under_the_average_but_into_the_top_three_is_shaved():
    # Day 4: two hours at 3.5 kW (under the 4.33 average, over the third 3.0) at a low price, then a dearer evening.
    # 7 kWh in the battery: both midday hours, or one of them and the evening. Before, the plan thought a midday
    # hour free and kept the battery for the evening; now 0.5 kW over the third costs 60 x 0.5/3 = 10, and covering
    # both midday hours wins.
    t0 = datetime(2026, 12, 4, 10, tzinfo=TZ)
    hours = [Hour(t0 + timedelta(hours=i), 1.0, 0.0, 3.5, 0.0) for i in range(2)] + \
            [Hour(t0 + timedelta(hours=8 + i), 1.5, 0.0, 1.0, 0.0) for i in range(2)]
    p = plan_battery(hours, 70, _bat(), end_value=0.5)
    assert p.steps[0].action == "discharge" and p.steps[1].action == "discharge"
    # the old way (one peak, the average as the limit) leaves one midday hour on the grid
    old = plan_battery(hours, 70, _bat(peak_kw=4.33, peak_n=1, peak_month=""), end_value=0.5)
    assert [s.action for s in old.steps[:2]].count("discharge") < 2


def test_cover_in_high_tariff_hours():
    # A cheap midday where the plan would hold for a dear evening; with cover on, the battery covers the house.
    t0 = datetime(2026, 12, 4, 10, tzinfo=TZ)
    hours = [Hour(t0 + timedelta(hours=i), 0.5, 0.0, 1.0, 0.0) for i in range(2)] + \
            [Hour(t0 + timedelta(hours=8 + i), 3.0, 0.0, 1.0, 0.0) for i in range(2)]
    plain = _bat(peak_kw=None, peak_price=0.0, peak_n=1, peak_month="")
    assert plan_battery(hours, 20, plain, end_value=0.5).steps[0].action == "hold"
    cover = _bat(peak_kw=None, peak_price=0.0, peak_n=1, peak_month="", cover=frozenset(h.start for h in hours[:2]))
    p = plan_battery(hours, 20, cover, end_value=0.5)
    assert p.steps[0].action == "discharge" and p.steps[1].action == "discharge"
    # an empty battery can't: it holds (buys) - never a dead end
    assert plan_battery(hours, 0, cover, end_value=0.5).steps[0].action == "hold"


def test_norway_steps():
    from energy_pilot.powertariff import tier_price, tier_slope
    from energy_pilot.ptsource import tiers_from

    rows = [{"effekttrinnFraKw": a, "effekttrinnTilKw": b, "fastleddInk": p, "time": h}
            for a, b, p in ((0, 2, 137.5), (2, 5, 220), (5, 10, 360)) for h in range(3)]
    t = tiers_from(rows)
    assert t == [[0.0, 2.0, 137.5], [2.0, 5.0, 220.0], [5.0, 10.0, 360.0]]
    assert tier_price(t, 1.9) == 137.5 and tier_price(t, 2.0) == 220.0 and tier_price(t, 50) == 360.0
    assert abs(tier_slope(t, 1.5) - (220 - 137.5) / 0.5) < 1e-9


def test_a_step_up_is_priced_by_the_step():
    # Known days 1.8, 1.8, 1.8 (step 0-2 kW). A new day at 3 kW lifts the average to 2.2: step 2-5, +82.5 a month.
    t0 = datetime(2026, 12, 4, 17, tzinfo=TZ)
    hours = [Hour(t0, 1.0, 0.0, 3.0, 0.0)]
    tiers = ((0.0, 2.0, 137.5), (2.0, 5.0, 220.0), (5.0, 10.0, 360.0))
    b = _bat(capacity_kwh=1, max_charge_kw=0.001, max_discharge_kw=0.001, peak_kw=1.8, peak_price=10.0,
             peak_days=(("01", 1.8), ("02", 1.8), ("03", 1.8)), peak_tiers=tiers, peak_guide=0.0)
    p = plan_battery(hours, 0, b, end_value=0)
    assert abs(p.cost - (3.0 + 82.5)) < 1e-6


def test_flanders_floor_and_areas():
    from energy_pilot.powertariff import AREAS

    be = AREAS["BE"]
    assert be["min_kw"] == 2.5 and len(be["areas"]) == 8 and all(40 < v < 70 for v in be["areas"].values())
    mp = MonthPeak({"month_peak": {"month": "2026-12", "peaks": {"01": 1.0}}})
    assert mp.limit(1, 2.5) == 2.5  # under 2.5 kW is free in Flanders


def test_flanders_only_in_flanders():
    from energy_pilot.powertariff import flanders

    assert flanders("BE", 51.05, 3.72)  # Ghent
    assert flanders("BE", 50.85, 4.35) is None  # Brussels
    assert flanders("BE", 50.41, 4.44) is None  # Charleroi (Wallonia)
    assert flanders("NL", 51.9, 4.5) is None


async def test_norway_lookup_only_when_asked(tmp_path, monkeypatch):
    from energy_pilot import ptsource

    called = []

    class _S:
        def __init__(self, *a, **k):
            called.append(1)

        async def __aenter__(self):
            raise RuntimeError("no network in tests")

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(ptsource.aiohttp, "ClientSession", _S)
    src = ptsource.PowerTariffSource(tmp_path)
    await src.refresh("NO", 59.91, 10.75)  # not asked: nothing sent
    assert called == []
    await src.refresh("NO", 59.91, 10.75, asked=1e12)  # asked: looked up
    assert called == [1]
    await src.refresh("SE", 59.3, 18.0, asked=2e12)  # not Norway: never
    assert called == [1]


def test_quarter_slots_add_up_in_an_hourly_window():
    # 12 kW for one quarter, nothing the rest: a 3 kW hour (Norway counts the hour), not 12
    from energy_pilot.engine import _windows

    t0 = datetime(2026, 12, 4, 17, tzinfo=TZ)
    hs = [Hour(t0 + timedelta(minutes=15 * i), 1.0, 0.0, 0.0, 0.0, 0.25) for i in range(4)]
    w = _windows(hs, [3.0, 0.0, 0.0, 0.0], _bat(peak_window_min=60))
    assert list(w.values()) == [3.0]
    w15 = _windows(hs, [3.0, 0.0, 0.0, 0.0], _bat(peak_window_min=15))
    assert max(w15.values()) == 12.0


def test_swedish_list_and_summer_price():
    from energy_pilot.powertariff import SE_COMPANIES, counts, kind, price_now

    assert len(SE_COMPANIES) >= 10 and all(c["price"] > 0 and c["peaks"] in (1, 3, 5) for c in SE_COMPANIES)
    lk = next(c for c in SE_COMPANIES if c["name"].startswith("Tekniska verken Linköping"))
    st = {"power_tariff_price": lk["price"], "power_tariff_price_off": lk["off"], "power_tariff_peaks": lk["peaks"],
          "power_tariff_hours": {"months": lk["months"], "days": lk["days"], "from": lk["from"], "to": lk["to"]}}
    assert kind(st, "SE") == (60, 5)
    july, jan = datetime(2026, 7, 1, 12, tzinfo=TZ), datetime(2026, 1, 10, 12, tzinfo=TZ)
    assert price_now(st, 45, july) == 23 and price_now(st, 45, jan) == 45
    assert counts(st, july)  # with a summer price, summer counts too (at that price)
    st.pop("power_tariff_price_off")
    assert not counts(st, july)  # without one, summer is free
