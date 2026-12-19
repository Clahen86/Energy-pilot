"""energy-charts answers but without tomorrow long after the auction (#196: NL on 18-12): tomorrow from Nord Pool."""

import asyncio
from zoneinfo import ZoneInfo

import pytest

from energy_pilot import sources

TZ = ZoneInfo("Europe/Amsterdam")


class Resp:
    def __init__(self, status, data=None):
        self.status, self.data = status, data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(self.status)

    async def json(self):
        return self.data


class Session:
    def __init__(self, ec_tomorrow=False, np_tomorrow=True):
        self.ec_tomorrow, self.np_tomorrow, self.asked = ec_tomorrow, np_tomorrow, []

    def get(self, url, params=None, timeout=None):
        self.asked.append((url, dict(params or {})))
        if url == sources.ENERGY_CHARTS:
            base = 1797548400  # 2026-12-18 00:00 Amsterdam
            n = 48 if self.ec_tomorrow else 24
            return Resp(200, {"unix_seconds": [base + 3600 * i for i in range(n)], "price": [50.0] * n})
        if url == sources.NORDPOOL and self.np_tomorrow and params["date"] == "2026-12-19":
            rows = [{"deliveryStart": f"2026-12-18T23:{m:02d}:00Z", "entryPerArea": {"NL": 80.0}} for m in (0, 15, 30, 45)]
            return Resp(200, {"multiAreaEntries": rows})
        return Resp(204)


def _at(monkeypatch, hour):
    real = sources.datetime

    class DT(real):
        @classmethod
        def now(cls, tz=None):
            return real(2026, 12, 18, hour, 0, tzinfo=tz)

    monkeypatch.setattr(sources, "datetime", DT)


def test_tomorrow_taken_from_nordpool(monkeypatch):
    _at(monkeypatch, 22)
    out = asyncio.run(sources.fetch_prices(Session(), "NL", TZ, {}, "EUR"))
    assert len(out) == 28
    tomorrow = [o for o in out if o["start"].startswith("2026-12-19")]
    assert len(tomorrow) == 4 and tomorrow[0]["spot"] == 0.08
    assert tomorrow[0]["end"].startswith("2026-12-19T00:15")
    assert out[0]["end"].startswith("2026-12-18T01:00")  # today keeps its hours


def test_not_asked_before_the_auction_or_when_there(monkeypatch):
    _at(monkeypatch, 10)
    s = Session()
    asyncio.run(sources.fetch_prices(s, "NL", TZ, {}, "EUR"))
    assert not any(u == sources.NORDPOOL for u, _ in s.asked)
    _at(monkeypatch, 22)
    s = Session(ec_tomorrow=True)
    assert len(asyncio.run(sources.fetch_prices(s, "NL", TZ, {}, "EUR"))) == 48
    assert not any(u == sources.NORDPOOL for u, _ in s.asked)


def test_nordpool_without_tomorrow_keeps_today(monkeypatch):
    _at(monkeypatch, 22)
    out = asyncio.run(sources.fetch_prices(Session(np_tomorrow=False), "NL", TZ, {}, "EUR"))
    assert len(out) == 24
