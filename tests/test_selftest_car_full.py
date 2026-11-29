"""A full car takes no power: the car test says so instead of blaming the charger."""
import asyncio
from types import SimpleNamespace

from energy_pilot import selftest as S


def _st(soc, plug=True):
    t = S.SelfTest.__new__(S.SelfTest)
    settings = {}
    t._stop = False
    t.ov = SimpleNamespace(settings=settings, save=settings.update, flow=lambda: {"plug": plug, "ev": 0}, _ev_soc=lambda: {"soc": soc})
    t.ctl = SimpleNamespace(calls=lambda *a, **k: [])
    return t


def test_a_full_car_is_skipped_not_failed():
    t = _st(100)
    asyncio.run(t._car())
    assert {(r["step"], r["result"], r["why"]) for r in t.state["results"]} == {
        ("start", "skipped", "car_full"), ("low", "skipped", "car_full"), ("stop", "skipped", "car_full")}


def test_unknown_level_is_tested_as_before():
    t = _st(None)
    seen = []

    async def step(part, step, calls, check, wait, base):
        seen.append(step)
        t._result(part, step, "failed", why="car_no_reaction")

    t._step = step
    asyncio.run(t._car())
    assert seen == ["start"]  # (not charging after start: the rest skipped)
