"""energy-charts.info down (#251: 503, no prices in SE3 after an update): Nord Pool's open data steps in."""

import asyncio
from zoneinfo import ZoneInfo

import pytest

from energy_pilot import sources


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
    def __init__(self, nordpool_ok=True):
        self.ok, self.asked = nordpool_ok, []

    def get(self, url, params=None, timeout=None):
        self.asked.append((url, dict(params or {})))
        if url == sources.ENERGY_CHARTS:
            return Resp(503)
        if url == sources.NORDPOOL and self.ok and params["date"] == "2026-12-17":
            rows = [{"deliveryStart": f"2026-12-16T23:{m:02d}:00Z", "entryPerArea": {params["deliveryArea"]: 100.0 + m}}
                    for m in (0, 15, 30, 45)]
            return Resp(200, {"multiAreaEntries": rows})
        return Resp(204)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    real = sources.datetime

    class DT(real):
        @classmethod
        def now(cls, tz=None):
            return real(2026, 12, 17, 20, 0, tzinfo=tz)

    monkeypatch.setattr(sources, "datetime", DT)


def test_nordpool_used_when_energy_charts_is_down():
    s = Session()
    out = asyncio.run(sources.fetch_prices(s, "SE3", ZoneInfo("Europe/Stockholm"), {}, "EUR"))
    assert len(out) == 4
    assert out[0]["start"].startswith("2026-12-17T00:00") and out[0]["spot"] == 0.1
    assert out[1]["end"].startswith("2026-12-17T00:30")
    assert any(u == sources.NORDPOOL and p["deliveryArea"] == "SE3" for u, p in s.asked)


def test_germany_is_asked_as_ger():
    s = Session()
    asyncio.run(sources.fetch_prices(s, "DE-LU", ZoneInfo("Europe/Berlin"), {}, "EUR"))
    assert any(p.get("deliveryArea") == "GER" for _, p in s.asked)


def test_both_down_still_fails_and_other_zones_unchanged():
    with pytest.raises(Exception):
        asyncio.run(sources.fetch_prices(Session(nordpool_ok=False), "SE3", ZoneInfo("Europe/Stockholm"), {}, "EUR"))
    s = Session()
    with pytest.raises(RuntimeError):
        asyncio.run(sources.fetch_prices(s, "ES", ZoneInfo("Europe/Madrid"), {}, "EUR"))
    assert not any(u == sources.NORDPOOL for u, _ in s.asked)
