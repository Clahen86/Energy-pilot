"""#378/#377: a NexBlue refuses phase change no. 7 in a session; the refused phase write stopped the whole start and the
car never charged. Now no phase write when already on those phases, and a refused one is skipped (the rest still goes)."""
import asyncio

from energy_pilot import control as C

PH = "select.nexblue_nb1620b_phase_mode"


class _HA:
    def __init__(self, phase_state):
        self.states = {PH: {"state": phase_state, "attributes": {"options": ["single_phase", "three_phase"]}}}
        self.done = []

    async def call_service(self, dom, svc, data):
        if data.get("entity_id") == PH:
            raise RuntimeError("Phase switch to three_phase refused: 6 phase switches in this charging session")
        self.done.append((dom, svc, data.get("entity_id")))


def _ctl(phase_state):
    ctl = C.Controller.__new__(C.Controller)
    ctl.ha = _HA(phase_state)
    ctl.entities = {"car": [PH]}
    return ctl


def test_no_phase_write_when_already_there():
    ctl = _ctl("three_phase")
    assert ctl._phase_call("car", {"intent": "charge", "ctx": {"phases": 3}}) == []


def test_refused_phase_write_is_skipped_and_held(monkeypatch):
    ctl = _ctl("single_phase")
    calls = ctl._phase_call("car", {"intent": "charge", "ctx": {"phases": 3}})
    assert calls and calls[0]["phase"] == "car"
    calls += [{"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.nexblue_oplader"}}]

    class _Ov:
        settings = {}

        def save(self, d):
            self.settings.update(d)

    ctl.ov = _Ov()
    for k, v in {"last_split": False, "last_confirm": None, "relays": {}, "last_send_error": None}.items():
        setattr(ctl, k, v)
    real_sleep = asyncio.sleep

    async def _fast(*_a, **_k):
        await real_sleep(0)
    monkeypatch.setattr(C.asyncio, "sleep", _fast)
    for name in ("_leaves", "_cur_waits", "_split", "_may_refuse", "_car_current", "_cur_every"):
        monkeypatch.setattr(ctl, name, lambda *_a, **_k: None, raising=False)

    async def _no_wait(*_a, **_k):
        return None
    monkeypatch.setattr(ctl, "_wait_unlocked", _no_wait, raising=False)
    res = asyncio.run(ctl._send(calls, part="car"))
    assert ("switch", "turn_on", "switch.nexblue_oplader") in ctl.ha.done
    assert ctl._phase_refused_now("car")
    assert ctl._phase_call("car", {"intent": "charge", "ctx": {"phases": 3}}) == []
    assert not str(res).startswith("failed")
