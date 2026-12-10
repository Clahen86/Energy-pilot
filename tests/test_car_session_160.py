"""#160: the car charged briefly in the start step (the session's energy went up), but a cloud's power said 0 W."""
import asyncio
from types import SimpleNamespace

from energy_pilot import selftest as S


def _st(session):
    t = S.SelfTest.__new__(S.SelfTest)
    settings = {}
    t._stop = False
    states = {"sensor.session": {"state": session[0], "attributes": {"unit_of_measurement": "kWh"}}}
    t.ov = SimpleNamespace(settings=settings, save=settings.update, flow=lambda: {"plug": True, "ev": 0},
                           _ev_soc=lambda: {"soc": None}, role=lambda r: "sensor.session" if r == "ev_session" else None)

    async def send(calls, force=False):
        return "ok"

    async def watch(check, wait_s, base):
        states["sensor.session"]["state"] = session[1]  # while the step was watched
        return False, {"ev": 0, "grid": 0}

    async def wake(*a):
        return None

    t.ctl = SimpleNamespace(calls=lambda *a, **k: [{"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.charge_now"}}],
                            _send=send, _matches=lambda c: None, ha=SimpleNamespace(states=states), entities={}, platforms={}, profile_key=lambda p: None)
    t._watch, t._wake = watch, wake
    t._alternatives = lambda calls, intent: []
    t._offline = lambda e: False
    return t


def test_session_up_is_a_start():
    t = _st(("0", "0.41"))
    asyncio.run(t._car())
    r = {x["step"]: x for x in t.state["results"]}
    assert r["start"]["result"] == "ok"
    assert r["low"]["why"] == "not_charging"


def test_session_still_is_no_reaction():
    t = _st(("0.41", "0.41"))
    asyncio.run(t._car())
    assert {x["step"]: x for x in t.state["results"]}["start"]["why"] == "car_no_reaction"
