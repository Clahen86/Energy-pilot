"""#134 Denmark: the user's own deal (buying and selling) from Strømligning, and Danfoss TLX's "grid power" as the sun."""
import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import stromligning as sl
from energy_pilot.detect import fits_role

TZ = ZoneInfo("Europe/Copenhagen")
PRICES = {"prices": [
    {"date": "2026-12-07T23:00:00.000Z", "resolution": "15m", "price": {"total": 1.58957}, "details": {"electricity": {"value": 1.07176}}},
    {"date": "2026-12-07T23:15:00.000Z", "resolution": "15m", "price": {"total": 1.6}, "details": {}},
    {"date": "bad"},
]}


class Resp:
    def __init__(self, data):
        self.data = data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def raise_for_status(self):
        pass

    async def json(self):
        return self.data


class Session:
    def __init__(self, data):
        self.data, self.asked = data, []

    def get(self, url, params=None, timeout=None):
        self.asked.append((url, params))
        return Resp(self.data)


def test_buy_prices_are_quarters_with_their_spot():
    rows = asyncio.run(sl.buy_prices(Session(PRICES), "vindstoed_elforbundet_2026", "radius_c", TZ))
    assert rows[0] == {"start": "2026-12-08T00:00:00+01:00", "end": "2026-12-08T00:15:00+01:00", "price": 1.58957, "spot": 1.07176}
    assert len(rows) == 2 and "spot" not in rows[1]


def test_sell_prices_by_start():
    s = Session(PRICES)
    out = asyncio.run(sl.sell_prices(s, "vindstoed_produktion", "radius_c", TZ))
    assert out[datetime(2026, 12, 8, 0, 0, tzinfo=TZ)] == 1.58957
    assert s.asked[0][0].endswith("/prices/production") and s.asked[0][1]["productId"] == "vindstoed_produktion"


def test_catalog_splits_buying_and_selling():
    data = [{"name": "Vindstød", "products": [{"id": "vindstoed_produktion", "name": "Produktion", "productType": "production"},
                                              {"id": "vindstoed_elforbundet_2026", "name": "Elforbundet.dk 2026", "productType": "variable"}]},
            {"name": "Andel Energi", "products": [{"id": "andel-energi_produktion", "name": "Produktion", "productType": "production"}]}]
    c = asyncio.run(sl.catalog(Session(data)))
    assert [x["id"] for x in c["sell"]] == ["andel-energi_produktion", "vindstoed_produktion"]
    assert c["buy"] == [{"id": "vindstoed_elforbundet_2026", "name": "Elforbundet.dk 2026", "company": "Vindstød"}]


def test_picked_deal_wins_over_a_price_sensor_and_sells_at_its_price():
    from energy_pilot.engine import Engine
    from energy_pilot.overview import Overview

    ov = Overview.__new__(Overview)
    ov.ha = SimpleNamespace(states={"sensor.stromligning_current_price_vat": {"state": "1.2", "attributes": {}}}, config={})
    ov.settings, ov.detected = {"sl_buy": "vindstoed_elforbundet_2026", "sl_sell": "vindstoed_produktion"}, {}
    assert ov.role("price") is None
    e = Engine.__new__(Engine)
    e.ov, e.sl_sell = ov, {datetime(2026, 12, 8, 12, tzinfo=TZ): 0.9}
    assert e.sell_prices() == {datetime(2026, 12, 8, 12, tzinfo=TZ): 0.9}


def test_danfoss_tlx_grid_power_is_the_sun():
    a = {"unit_of_measurement": "W", "device_class": "power"}
    assert fits_role("pv_power", "sensor.danfoss_tlx_pro_485702n402_grid_power_total", a, None)
    assert not fits_role("grid_power", "sensor.danfoss_tlx_pro_053702r304_grid_power_total", a, None)
    assert fits_role("grid_power", "sensor.p1_meter_active_power", a, None)
