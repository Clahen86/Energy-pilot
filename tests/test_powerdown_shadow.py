"""Octopus Power Down sessions: joined only while Energy Pilot controls the battery - never in shadow."""
import asyncio
from types import SimpleNamespace

from energy_pilot import powerdown
from energy_pilot.engine import Engine


def _eng(mode):
    e = Engine.__new__(Engine)
    e.ov = SimpleNamespace(controller=SimpleNamespace(mode=lambda part: mode), settings={})
    return e


def test_shadow_joins_nothing(monkeypatch):
    called = []

    async def join(*a, **k):
        called.append(1)
        return []

    monkeypatch.setattr(powerdown, "join", join)
    asyncio.run(_eng("shadow").join_power_down())
    assert not called
