"""Prices from every kind of price integration, today and tomorrow, and filling what's missing."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.pricefeed import collect, parse

TZ = ZoneInfo("Europe/Copenhagen")
DAY0 = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
T1 = DAY0 + timedelta(days=1)


def iso(d):
    return d.isoformat()


def test_stromligning_today_and_tomorrow_entity():
    states = {
        "sensor.stromligning_current_price_vat": {"attributes": {"unit_of_measurement": "kr/kWh", "prices": [
            {"start": iso(DAY0 + timedelta(hours=h)), "end": iso(DAY0 + timedelta(hours=h + 1)), "price": 2.0} for h in range(24)]}},
        "binary_sensor.stromligning_tomorrow_available_vat": {"attributes": {"prices": [
            {"start": iso(T1 + timedelta(hours=h)), "end": iso(T1 + timedelta(hours=h + 1)), "price": 1.5} for h in range(24)]}},
    }
    prices, info = collect(states, "sensor.stromligning_current_price_vat", [], TZ)
    assert prices[T1 + timedelta(hours=5)] == 1.5 and len(prices) == 48 and not info["tomorrow_missing"]


def test_nordpool_tibber_eds_shapes():
    nordpool = parse({"unit_of_measurement": "EUR/MWh", "raw_today": [{"start": DAY0, "end": DAY0 + timedelta(hours=1), "value": 100.0}],
                      "tomorrow": [50.0] * 24}, TZ, DAY0)
    assert nordpool[DAY0] == 0.1 and nordpool[T1 + timedelta(hours=3)] == 0.05
    tibber = parse({"today": [{"startsAt": iso(DAY0), "total": 0.31}]}, TZ, DAY0)
    assert tibber[DAY0] == 0.31
    eds = parse({"forecast": [{"hour": iso(T1), "price": 1.2}]}, TZ, DAY0)
    assert eds[T1] == 1.2


def test_missing_tomorrow_is_filled_at_the_users_level():
    states = {"sensor.my_price": {"attributes": {"prices": [{"start": iso(DAY0 + timedelta(hours=h)), "price": 3.0} for h in range(24)]}}}
    own = [{"start": iso(DAY0 + timedelta(hours=h)), "price": 2.5} for h in range(48)]  # own spot prices, 0.5 lower
    prices, info = collect(states, "sensor.my_price", own, TZ)
    assert prices[T1 + timedelta(hours=8)] == 3.0 and info["filled"] == 24


def test_spot_prices_past_tomorrow_are_no_estimated_tomorrow():
    """All of tomorrow known (Strømligning): the spot prices reaching into the day after fill those hours, but the plan's
    "tomorrow is estimated" note must not show - it said so while every hour of tomorrow was known."""
    states = {"sensor.my_price": {"attributes": {"prices": [{"start": iso(DAY0 + timedelta(hours=h)), "price": 3.0} for h in range(48)]}}}
    own = [{"start": iso(DAY0 + timedelta(hours=h)), "price": 2.5} for h in range(51)]  # 3 hours into the day after
    prices, info = collect(states, "sensor.my_price", own, TZ)
    assert DAY0 + timedelta(days=2, hours=2) in prices  # still filled for the planner
    assert info["filled"] == 0


def test_own_quarters_inside_the_last_known_hour_are_not_estimated():
    """Strømligning in hours, Energy Pilot's own prices in quarters: 23:15-23:45 tomorrow lie inside the known 23:00
    hour - no "tomorrow is estimated" (it showed with every hour of tomorrow known)."""
    states = {"sensor.my_price": {"attributes": {"prices": [
        {"start": iso(DAY0 + timedelta(hours=h)), "end": iso(DAY0 + timedelta(hours=h + 1)), "price": 3.0} for h in range(48)]}}}
    own = [{"start": iso(DAY0 + timedelta(minutes=15 * q)), "price": 2.5} for q in range(48 * 4)]
    prices, info = collect(states, "sensor.my_price", own, TZ)
    assert info["filled"] == 0
    assert prices[T1 + timedelta(hours=23)] == 3.0


def test_octopus_rates_import_and_export_apart():
    base = "octopus_energy_electricity_19l1234_2100"
    t1 = DAY0 + timedelta(days=1)
    rate = lambda d, h, v: {"start": iso(d + timedelta(minutes=30 * h)), "end": iso(d + timedelta(minutes=30 * h + 30)), "value_inc_vat": v}
    states = {
        f"event.{base}_current_day_rates": {"state": "2026-11-08T00:00:00", "attributes": {"rates": [rate(DAY0, h, 0.20) for h in range(48)]}},
        f"event.{base}_next_day_rates": {"state": "x", "attributes": {"rates": [rate(t1, h, 0.10) for h in range(48)]}},
        f"event.{base}_export_current_day_rates": {"state": "x", "attributes": {"rates": [rate(DAY0, h, 0.15) for h in range(48)]}},
    }
    prices, info = collect(states, f"event.{base}_current_day_rates", [], TZ)
    assert prices[DAY0 + timedelta(minutes=30)] == 0.20 and prices[t1 + timedelta(hours=3)] == 0.10  # half hours, tomorrow too
    assert 0.15 not in prices.values()  # export kept apart
    from energy_pilot.pricefeed import now_price

    assert now_price(states, f"event.{base}_current_day_rates", TZ) == 0.20  # an event entity's state isn't a price


def test_stromligning_tomorrow_spot_price_is_not_mixed_in():
    """Bug: tomorrow's spot price alone (…_tomorrow_spotprice_vat) overwrote the full price."""
    full = [{"start": iso(T1 + timedelta(hours=h)), "price": 4.8 if h == 18 else 2.4} for h in range(24)]
    spot = [{"start": iso(T1 + timedelta(hours=h)), "price": 3.4 if h == 18 else 1.0} for h in range(24)]
    exvat = [{"start": iso(T1 + timedelta(hours=h)), "price": 3.9 if h == 18 else 1.9} for h in range(24)]
    states = {
        "sensor.stromligning_current_price_vat": {"attributes": {"prices": [{"start": iso(DAY0), "price": 2.0}]}},
        "binary_sensor.stromligning_tomorrow_available_vat": {"attributes": {"prices": full}},
        "binary_sensor.stromligning_tomorrow_spotprice_vat": {"attributes": {"prices": spot}},
        "binary_sensor.stromligning_tomorrow_available": {"attributes": {"prices": exvat}},  # without VAT
    }
    prices, _ = collect(states, "sensor.stromligning_current_price_vat", [], TZ)
    assert prices[T1 + timedelta(hours=18)] == 4.8


def test_amber_forecast_sensor_is_the_companion():
    from energy_pilot.pricefeed import companions

    states = {"sensor.amber_general_price": {"attributes": {}},
              "sensor.amber_general_forecast": {"attributes": {"forecasts": [{"start_time": iso(T1), "per_kwh": 0.3}]}},
              "sensor.amber_feed_in_forecast": {"attributes": {"forecasts": [{"start_time": iso(T1), "per_kwh": 0.1}]}}}
    assert companions(states, "sensor.amber_general_price") == ["sensor.amber_general_price", "sensor.amber_general_forecast"]


def test_edf_tempo_from_colours():
    """Tempo: a day runs 06-06, off-peak 22-06; tomorrow red -> tonight is still today's colour, tomorrow is dear."""
    from datetime import datetime

    from energy_pilot import tempo

    st = lambda v: {"state": v, "attributes": {}}
    states = {
        "sensor.tarif_actuel_tempo_6kva_ttc": st("0.1612"),
        "sensor.tarif_tempo_couleur_aujourd_hui": st("Bleu"),
        "sensor.tarif_tempo_couleur_demain": st("Rouge"),
        "sensor.tarif_tempo_couleur_hier": st("Blanc"),
        "sensor.tarif_bleu_tempo_heures_creuses_ttc": st("0.1325"),
        "sensor.tarif_bleu_tempo_heures_pleines_ttc": st("0.1612"),
        "sensor.tarif_blanc_tempo_heures_creuses_ttc": st("0.1499"),
        "sensor.tarif_blanc_tempo_heures_pleines_ttc": st("0.1871"),
        "sensor.tarif_rouge_tempo_heures_creuses_ttc": st("0.1575"),
        "sensor.tarif_rouge_tempo_heures_pleines_ttc": st("0.7060"),
    }
    now = datetime(2026, 11, 8, 13, tzinfo=TZ)
    p = tempo.prices(states, TZ, now)
    d = now.replace(hour=0)
    assert p[d + timedelta(hours=3)] == 0.1499  # 03:00 belongs to yesterday's (white) Tempo day
    assert p[d + timedelta(hours=14)] == 0.1612 and p[d + timedelta(hours=23)] == 0.1325  # today blue
    assert p[d + timedelta(days=1, hours=9)] == 0.7060  # tomorrow red, peak
    prices, _ = collect(states, "sensor.tarif_actuel_tempo_6kva_ttc", [], TZ)
    assert max(prices.values()) == 0.7060


def test_edf_tempo_keeps_the_night_over_midnight():
    """#215: no "yesterday" sensor and the colours unknown just after midnight - the night until 06:00 keeps its price."""
    from datetime import datetime

    from energy_pilot import tempo

    st = lambda v: {"state": v, "attributes": {}}
    states = {"sensor.tarif_tempo_couleur_aujourd_hui": st("Blanc"), "sensor.tarif_tempo_couleur_demain": st("Bleu"),
              "sensor.tarif_bleu_tempo_heures_creuses_ttc": st("0.1325"), "sensor.tarif_bleu_tempo_heures_pleines_ttc": st("0.1612"),
              "sensor.tarif_blanc_tempo_heures_creuses_ttc": st("0.1499"), "sensor.tarif_blanc_tempo_heures_pleines_ttc": st("0.1871")}
    tempo.prices(states, TZ, datetime(2026, 12, 14, 23, tzinfo=TZ))
    states["sensor.tarif_tempo_couleur_aujourd_hui"] = st("unknown")
    states["sensor.tarif_tempo_couleur_demain"] = st("unknown")
    p = tempo.prices(states, TZ, datetime(2026, 12, 15, 0, 3, tzinfo=TZ))
    d = datetime(2026, 12, 15, tzinfo=TZ)
    assert p[d] == 0.1499 and p[d + timedelta(hours=5)] == 0.1499  # still the white day's night
    assert p[d + timedelta(hours=10)] == 0.1612  # the blue day announced yesterday


def test_more_price_integrations_formats():
    """ENTSO-E, Frank Energie, Zonneplan and Energi Data Service, as their source code writes them."""
    entsoe = parse({"prices_today": [{"time": iso(DAY0), "price": 0.21}], "prices_tomorrow": [{"time": iso(T1), "price": 0.19}]}, TZ, DAY0)
    assert entsoe[DAY0] == 0.21 and entsoe[T1] == 0.19
    frank = parse({"prices": [{"from": iso(DAY0), "till": iso(DAY0 + timedelta(hours=1)), "price": 0.31}]}, TZ, DAY0)
    assert frank[DAY0] == 0.31
    zonneplan = parse({"forecast": [{"datetime": iso(T1), "electricity_price": 2512345}]}, TZ, DAY0)
    assert abs(zonneplan[T1] - 0.2512345) < 1e-9  # tenths of a micro-euro
    # its newer shape (#253): "start_date" and the price inside {"amount": …}
    newer = parse({"forecast": [{"start_date": iso(T1), "price_tax_included": {"amount": 3312229},
                                 "price_tax_excluded": {"amount": 2203748}, "epex_price": 0.165}]}, TZ, DAY0)
    assert abs(newer[T1] - 0.3312229) < 1e-9
    eds = parse({"raw_today": [{"hour": iso(DAY0), "price": 1.9}], "raw_tomorrow": [{"hour": iso(T1), "price": 1.7}]}, TZ, DAY0)
    assert eds[T1] == 1.7


def test_prices_from_an_integrations_action():
    """Nord Pool/Tibber built into Home Assistant give the coming prices only through an action."""
    states = {"sensor.nord_pool_dk1_current_price": {"state": "0.32", "attributes": {}}}
    service = [{"start": iso(DAY0 + timedelta(hours=h)), "price": 0.3 + h / 100} for h in range(48)]
    prices, info = collect(states, "sensor.nord_pool_dk1_current_price", [], TZ, service)
    assert len(prices) == 48 and prices[T1 + timedelta(hours=2)] == 0.3 + 26 / 100 and not info["tomorrow_missing"]


def test_bare_lists_on_the_days_the_clocks_change():
    # Nord Pool's bare "today" list: 25 hours when the clocks go back, 23 when they go forward - every price on its
    # own hour, not spread over 24 wall-clock hours (57.6 minutes apart, which also looked like quarter-hours).
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Z

    from energy_pilot.engine import resolution
    from energy_pilot.pricefeed import parse as _parse

    cph = _Z("Europe/Copenhagen")
    back = _parse({"today": [float(i) for i in range(25)]}, cph, _dt(2026, 10, 25, tzinfo=cph))
    assert all(k.minute == 0 for k in back) and back[_dt(2026, 10, 25, 23, tzinfo=cph)] == 24.0
    assert back[_dt(2026, 10, 25, 1, tzinfo=cph)] == 1.0 and back[_dt(2026, 10, 25, 3, tzinfo=cph)] == 4.0
    assert resolution(back, _dt(2026, 10, 25, tzinfo=cph)) == 60
    assert len(back) == 25 and len({k.timestamp() for k in back}) == 25  # both 02:00 kept, each its own hour
    fwd = _parse({"today": [float(i) for i in range(23)]}, cph, _dt(2026, 3, 29, tzinfo=cph))
    assert len(fwd) == 23 and all(k.minute == 0 for k in fwd)
    assert fwd[_dt(2026, 3, 29, 3, tzinfo=cph)] == 2.0 and fwd[_dt(2026, 3, 29, 23, tzinfo=cph)] == 22.0
    q = _parse({"today": [float(i) for i in range(100)]}, cph, _dt(2026, 10, 25, tzinfo=cph))
    assert all(k.minute in (0, 15, 30, 45) for k in q) and q[_dt(2026, 10, 25, 23, 45, tzinfo=cph)] == 99.0
    assert len(q) == 100
    stamped = _parse({"prices": [{"start": f"2026-10-25T02:00:00+0{o}:00", "price": float(o)} for o in (2, 1)]}, cph,
                     _dt(2026, 10, 25, tzinfo=cph))
    assert sorted(stamped.values()) == [1.0, 2.0]  # the same two from a list with times


def test_a_fixed_price_counts_for_every_hour():
    # An input_number with one price and no list (and no spot prices to fill with): the same price for today and
    # tomorrow, so there is a plan - before there were no prices at all.
    from zoneinfo import ZoneInfo as _Z

    from energy_pilot.pricefeed import collect

    states = {"input_number.energy_buy_price": {"state": "0.5", "attributes": {"min": 0, "max": 100}}}
    prices, info = collect(states, "input_number.energy_buy_price", [], _Z("Pacific/Auckland"))
    assert len(prices) == 48 and set(prices.values()) == {0.5} and not info["tomorrow_missing"]
    assert collect({"input_number.p": {"state": "unknown"}}, "input_number.p", [], _Z("UTC"))[0] == {}
    # Spot prices of its own to fill with: those, not a flat line
    own = [{"start": "2026-11-28T00:00:00+00:00", "price": 1.0}]
    p2, _ = collect({"sensor.p": {"state": "0.5", "attributes": {}}}, "sensor.p", own, _Z("UTC"))
    assert set(p2.values()) == {1.0}


def test_end_value_never_above_what_a_kwh_saves_184():
    """#184: a lossy battery (85 %) on a narrow spread valued its kWh above what using it saves - it never discharged."""
    from datetime import datetime, timezone

    from energy_pilot.engine import Battery, Hour, end_price, plan_battery, use_value

    t0 = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
    pr = lambda h: 0.285 if h % 24 < 6 else 0.38 if 17 <= h % 24 < 21 else 0.32
    hours = [Hour(t0 + timedelta(hours=i), pr(12 + i), 0.0, 0.6, 0.0) for i in range(36)]
    b = Battery(capacity_kwh=14, max_charge_kw=5, max_discharge_kw=5, min_soc=10, efficiency=0.85, wear=0.03)
    p = plan_battery(hours, 40, b, end_value=min(end_price(hours, b), use_value(hours, b)))
    assert any(s.action == "discharge" for s in p.steps)
    assert not any(s.action == "charge_grid" for s in p.steps)  # nothing bought just to keep
