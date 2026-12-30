"""#439: an Italian user picked their offer under "your deal" but no price sensor - Energy Pilot ran on remembered
prices from an old sensor. With no buy price chosen, the deal picked is the buy price (an index-linked one follows
the PUN sensor picked as the sell price, hour by hour); a chosen price still wins."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.overview import Overview
from energy_pilot.pricememo import PriceMemory
from energy_pilot.tariffs import IT_COMMON, offer_prices

TZ = ZoneInfo("Europe/Rome")
FIXED = {"id": "it:FIX", "name": "Luce Fissa", "supplier": "Esempio", "monthly": 10, "fit": None, "partial": True,
         "periods": [{"from": "01-01", "to": "12-31", "rules": [{"days": None, "from": 0, "to": 1440, "rate": 0.12}]}]}
# PUN + spread, the month's PUN (0.10) folded in: 0.02 spread + 0.10 * 1.21
PUN = {"id": "it:PUN", "name": "Luce Indice", "supplier": "Esempio", "monthly": 10, "fit": None, "partial": True,
       "index_of": "PUN", "index_val": 0.10, "index_mult": 1.21,
       "periods": [{"from": "01-01", "to": "12-31", "rules": [{"days": None, "from": 0, "to": 1440, "rate": 0.141}]}]}


class TF:
    def __init__(self, *deals):
        self.c = {"sched": list(deals)}


def ha(states=None):
    class HA:
        config = {"time_zone": "Europe/Rome", "country": "IT"}

    h = HA()
    h.states = states or {}
    return h


def pun_sensor(day0):
    attrs = {"friendly_name": "PUN prezzo zonale"}
    for i in range(24):
        attrs[(day0 + timedelta(hours=i)).isoformat(sep=" ")] = 0.20 if 17 <= i < 21 else 0.10
    return {"state": "0.1", "attributes": attrs}


def make(tmp_path, settings, states=None, deals=(FIXED,)):
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps(settings))
    ov = Overview(ha(states), tmp_path)
    ov.tariffs = TF(*deals)
    return ov


def test_offer_prices_fixed_and_indexed():
    day0 = datetime(2026, 12, 30, tzinfo=TZ)
    fixed = offer_prices(FIXED, day0, TZ)
    assert len(fixed) == 48 and all(abs(v - (0.12 + IT_COMMON)) < 1e-9 for v in fixed.values())
    idx = {day0 + timedelta(hours=18): 0.20}
    got = offer_prices(PUN, day0, TZ, idx)
    assert abs(got[day0 + timedelta(hours=18)] - (0.141 + 1.21 * 0.10 + IT_COMMON)) < 1e-6
    assert abs(got[day0 + timedelta(hours=3)] - (0.141 + IT_COMMON)) < 1e-6  # no index hour: the month's value
    bare = {**PUN, "index": "PUN"}
    bare.pop("index_val")
    assert offer_prices(bare, day0, TZ) == {}  # only the spread and no PUN: can't be priced
    assert len(offer_prices(bare, day0, TZ, idx)) == 1  # only the hours the PUN is known


def test_the_offer_is_the_buy_price_when_none_is_chosen(tmp_path):
    ov = make(tmp_path, {"roles": {}, "tariff_current": "it:FIX"})
    now = datetime.now(TZ)
    m = PriceMemory(tmp_path / "energy_pilot_prices.json")  # an old sensor's prices remembered
    m.keep({now.replace(minute=0, second=0, microsecond=0) - timedelta(days=1, hours=i): 0.30 for i in range(24)}, "sensor.old", now)
    m.save()
    ov.plan()
    assert ov.price_info.get("offer") == "Luce Fissa (Esempio)"
    assert not ov.price_info.get("unchosen") and not ov.price_info.get("remembered")
    assert ov.fine_prices and all(abs(v - (0.12 + IT_COMMON)) < 1e-9 for v in ov.fine_prices.values())


def test_indexed_offer_follows_the_pun_sell_sensor(tmp_path):
    day0 = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    ov = make(tmp_path, {"roles": {"sell_price": "sensor.pun_prezzo_zonale"}, "tariff_current": "it:PUN"},
              {"sensor.pun_prezzo_zonale": pun_sensor(day0)}, deals=(PUN,))
    ov.plan()
    assert ov.price_info.get("offer")
    p = ov.fine_prices
    evening = next(v for k, v in p.items() if k.hour == 18 and k.date() == day0.date())
    night = next(v for k, v in p.items() if k.hour == 3 and k.date() == day0.date())
    assert abs(evening - night - 1.21 * 0.10) < 1e-6  # the PUN's own shape, hour by hour


def test_a_chosen_price_still_wins(tmp_path):
    states = {"sensor.my_price": {"state": "0.25", "attributes": {"unit_of_measurement": "EUR/kWh"}}}
    ov = make(tmp_path, {"roles": {"price": "sensor.my_price"}, "tariff_current": "it:FIX"}, states)
    ov.plan()
    assert not ov.price_info.get("offer")
    assert ov.fine_prices and all(v == 0.25 for v in ov.fine_prices.values())


def test_own_tariff_or_spot_wins(tmp_path):
    for extra in ({"price_source": "spot"}, {"price_source": "tou", "tou": [{"from": "00:00", "to": "24:00", "price": 0.2}]}):
        ov = make(tmp_path, {"roles": {}, "tariff_current": "it:FIX", **extra})
        assert ov._offer_prices({}, TZ, datetime.now(TZ)) == ({}, None)


def test_no_deal_picked_still_says_unchosen(tmp_path):
    ov = make(tmp_path, {"roles": {}})
    now = datetime.now(TZ)
    m = PriceMemory(tmp_path / "energy_pilot_prices.json")
    m.keep({now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=i): 0.30 for i in range(48)}, "sensor.old", now)
    m.save()
    ov.plan()
    assert ov.price_info.get("unchosen") and not ov.price_info.get("offer")
