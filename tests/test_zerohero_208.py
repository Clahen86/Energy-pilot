"""#208: GloBird's ZEROHERO pays $1 a day for (almost) no import 6-9 pm, and 10 c/kWh more for export then. Read
from the plan's incentives; the plan keeps the battery for those hours, and a learned margin keeps the meter at 0."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import zerohero as Z
from energy_pilot.au_plans import parse as au_parse

INC = [{"category": "OTHER", "description": "Perfect if you love free stuff", "displayName": "Perfect if you love free stuff",
        "eligibility": "$0.00 for the first 50kwh/day between 12pm-3pm (Local Time), excluding controlled load."},
       {"category": "OTHER", "description": "ZEROHERO Credit", "displayName": "ZEROHERO Credit",
        "eligibility": "$1/Day when imports are 0.03 kWh/hour or less, between 6pm-9pm (Local Time)."},
       {"category": "OTHER", "description": "Super Export Credit", "displayName": "Super Export Credit",
        "eligibility": "10 cents/kWh applies to the first 15 kWh of exports between 6pm-9pm (Local Time) everyday, and is inclusive of any other Feed-in tariff as applicable in Energy Plan."},
       {"category": "OTHER", "description": "Critical Peak-Export Credit", "displayName": "Critical Peak-Export Credit",
        "eligibility": "$1/kWh applies to any export during a Critical Peak-Export event."}]
TZ = ZoneInfo("Australia/Melbourne")


def test_read_from_the_plan():
    r = Z.parse(INC)
    assert r["zero"] == {"from": 1080, "to": 1260, "kwh_h": 0.03, "credit": 1.0}
    assert r["xbonus"] == {"from": 1080, "to": 1260, "rate": 0.1, "cap_kwh": 15.0}
    plan = {"planId": "GLO1", "displayName": "ZEROHERO", "brandName": "GloBird", "electricityContract": {
        "incentives": INC, "tariffPeriod": [{"rateBlockUType": "singleRate", "singleRate": {"rates": [{"unitPrice": "0.3"}]},
                                             "dailySupplyCharge": "1.0"}]}}
    assert au_parse(plan)["zero"]["credit"] == 1.0
    assert Z.parse([{"eligibility": "Something else entirely"}]) == {}


def _hours():
    t0 = datetime(2026, 12, 24, 16, tzinfo=TZ)
    return [SimpleNamespace(start=t0 + timedelta(hours=i), price=0.38, sell=0.0, house=0.8, sun=0.0) for i in range(6)]


def test_the_plan_keeps_the_battery_for_the_hours():
    hs = _hours()
    Z.apply(hs, Z.parse(INC), TZ)
    assert hs[0].price == 0.38 and hs[1].price == 0.38  # 16, 17: before
    assert hs[2].price > 0.38 + 0.4 and hs[2].sell == 0.1  # 18-20: the credit over 2.4 kWh, and the export bonus
    assert hs[5].price == 0.38  # 21: after


class OV:
    def __init__(self):
        self.settings = {}

    def save(self, d):
        self.settings.update(d)


def test_the_margin_learns(monkeypatch):
    ov, now = OV(), [1000.0]
    monkeypatch.setattr(Z.time, "time", lambda: now[0])
    m, rule = Z.Margin(ov), Z.parse(INC)["zero"]
    t = datetime(2026, 12, 24, 18, 0, tzinfo=TZ)
    m.see(rule, t, 0)
    for _ in range(12):  # an hour with 200 W bought for a minute each 5 min: 0.04 kWh > 0.02
        now[0] += 300
        m.see(rule, t, 600)
    m.see(rule, t.replace(hour=19), 0)
    assert m.w == 150
    for h in (20, 21, 22, 23):  # calm hours: down a little after three
        now[0] += 3600
        m.see(rule, t.replace(hour=h % 24), 0)
    assert m.w == 140


def test_only_the_picked_deal():
    d = {"id": "au:1", **Z.parse(INC)}
    eng = SimpleNamespace(ov=SimpleNamespace(settings={"tariff_current": "au:1"}, tariffs=SimpleNamespace(c={"sched": [d]})))
    assert Z.deal(eng) is d
    assert Z.now_rule(eng, datetime(2026, 12, 24, 19, tzinfo=TZ)) and not Z.now_rule(eng, datetime(2026, 12, 24, 21, tzinfo=TZ))
    eng.ov.settings = {}
    assert Z.deal(eng) is None
