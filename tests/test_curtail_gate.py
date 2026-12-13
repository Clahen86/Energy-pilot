"""Stopping sales, done carefully: at most 6 stops a day, a short gap between two negative stretches is bridged (the
limit stays at 0), and the first stop on an installation is checked - an inverter whose limit doesn't stop the export
gets its setting back and isn't stopped that way again (the self-check says so)."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import curtail as C
from energy_pilot.curtail import Curtail

E = "number.growatt_export_limit"


class HA:
    def __init__(self):
        self.states = {E: {"state": "100", "attributes": {"unit_of_measurement": "%"}}}
        self.calls = []

    async def call_service(self, dom, svc, data):
        self.calls.append((dom, svc, data))
        self.states[data["entity_id"]]["state"] = str(data.get("value"))


class Ov:
    def __init__(self, ha, prices, grid):
        self.ha, self.prices, self.grid = ha, prices, grid
        self.settings = {"curtail": {"on": True, "entity": E, "value": 0}}
        self.engine = SimpleNamespace(tz=timezone.utc, sell_prices=lambda: self.prices,
                                      sell_at=lambda p, w, f: p[max([k for k in p if k <= w] or [min(p)])])

    def save(self, d):
        self.settings.update(d)

    def plan(self):
        return {}

    def flow(self):
        return {"grid": self.grid[0], "grid_measured": True}


def make(prices, grid=-3000.0, verified="ok"):
    ha = HA()
    ov = Ov(ha, prices, [grid])
    ctl = SimpleNamespace(mode=lambda p: "control", profile_key=lambda p: "growatt")
    c = Curtail(ha, ov, ctl)
    if verified:
        ov.settings["curtail_check"] = {"verified": {f"growatt:{E}": verified}}
    return ha, ov, c


def at(monkeypatch, t):
    monkeypatch.setattr(C.time, "time", lambda: t.timestamp())

    class DT(datetime):
        @classmethod
        def now(cls, tz=None):
            return t

    monkeypatch.setattr(C, "datetime", DT)


T0 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)


def values(ha):
    return [c[2]["value"] for c in ha.calls]


def test_a_short_gap_is_bridged(monkeypatch):
    q = lambda m: T0 + timedelta(minutes=m)  # noqa: E731
    ha, ov, c = make({q(0): -0.1, q(15): 0.02, q(30): -0.1, q(45): 0.3})
    for m in (0, 15, 20, 30):
        at(monkeypatch, q(m))
        asyncio.run(c.tick())
    assert values(ha) == [0]  # set once: through the 15 minutes above 0, not lifted and set again
    at(monkeypatch, q(45))
    asyncio.run(c.tick())
    assert values(ha) == [0, 100]  # then lifted for good


def test_a_long_gap_is_not_bridged(monkeypatch):
    q = lambda m: T0 + timedelta(minutes=m)  # noqa: E731
    ha, ov, c = make({q(0): -0.1, q(15): 0.02, q(60): -0.1})
    for m in (0, 15):
        at(monkeypatch, q(m))
        asyncio.run(c.tick())
    assert values(ha) == [0, 100]


def test_at_most_six_stops_a_day(monkeypatch):
    prices = {}
    for k in range(16):  # negative and positive by turns, an hour each
        prices[T0.replace(hour=0) + timedelta(hours=k)] = -0.1 if k % 2 == 0 else 0.5
    ha, ov, c = make(prices)
    for k in range(16):
        at(monkeypatch, T0.replace(hour=0) + timedelta(hours=k, minutes=5))
        asyncio.run(c.tick())
    assert values(ha).count(0) == C.DAY_STARTS
    assert c.last.get("capped") is True or c.last.get("want") is False


def test_the_first_stop_is_seen_to_work(monkeypatch):
    ha, ov, c = make({T0: -0.1}, grid=-3000.0, verified=None)
    at(monkeypatch, T0)
    asyncio.run(c.tick())
    assert ov.settings["curtail_check"]["pending"]["before"] == -3000.0
    ov.grid[0] = -40.0  # the export stopped
    at(monkeypatch, T0 + timedelta(minutes=2))
    asyncio.run(c.tick())
    assert c.verdict() == "ok" and not ov.settings["curtail_check"].get("pending")
    assert c.checks() == []


def test_an_inverter_that_goes_on_selling_is_given_up(monkeypatch):
    ha, ov, c = make({T0: -0.1}, grid=-3000.0, verified=None)
    at(monkeypatch, T0)
    asyncio.run(c.tick())
    at(monkeypatch, T0 + timedelta(minutes=2))
    asyncio.run(c.tick())
    assert c.verdict() is None  # still waiting
    ov.grid[0] = -2800.0
    at(monkeypatch, T0 + timedelta(minutes=6))
    asyncio.run(c.tick())
    assert c.verdict() == "failed"
    assert values(ha) == [0, 100] and ov.settings["curtail_saved"] is None  # the owner's value back
    chk = c.checks()
    assert chk and chk[0]["key"] == "curtail_no_effect" and chk[0]["fix"]["curtail"]["on"] is False
    at(monkeypatch, T0 + timedelta(minutes=30))
    asyncio.run(c.tick())
    assert values(ha) == [0, 100] and c.last.get("no_effect")  # not tried again


def test_no_sun_going_out_nothing_to_check(monkeypatch):
    ha, ov, c = make({T0: -0.1}, grid=200.0, verified=None)
    at(monkeypatch, T0)
    asyncio.run(c.tick())
    assert values(ha) == [0] and not ov.settings["curtail_check"].get("pending")


def test_another_setting_is_checked_afresh():
    ha, ov, c = make({T0: -0.1}, verified="failed")
    assert c.verdict() == "failed"
    ov.settings["curtail"]["entity"] = "number.growatt_export_power_rate"
    assert c.verdict() is None
