"""#164: a cloud reading lagging back to a value Energy Pilot wrote itself (Teslemetry's backup reserve following the
level) is set again, but not taken for another system steering."""
import asyncio
import time

from energy_pilot import control as C
from test_drift import FakeHA


def _ctl(ha, want):
    c = C.Controller.__new__(C.Controller)
    c.ha, c.last, c.log, c.drift = ha, {}, {}, {}
    c.intents = lambda **_k: {"battery": want[0]}
    c.mode = lambda part: "control"
    c.calls = lambda part, w: [{"domain": "number", "service": "set_value",
                                "data": {"entity_id": "number.reserve", "value": w["ctx"]["soc"]}}]
    c.blocked = lambda part: None
    c.profile_key = lambda part="battery": "tesla"
    c.is_battery = lambda part: True
    c._restore = lambda part, intent: []
    c._pool = lambda part="battery": ["number.reserve"]
    c.ov = type("O", (), {"settings": {}, "flow": lambda self: {"soc": 85}})()
    return c


def _run(monkeypatch, lag_to):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    ha = FakeHA({"number.reserve": {"state": "50"}})
    want = [{"intent": "hold", "ctx": {"soc": 85}}]
    c = _ctl(ha, want)
    asyncio.run(c.tick())
    want[0] = {"intent": "hold", "ctx": {"soc": 84}}
    asyncio.run(c.tick())
    for _ in range(3):
        ha.states["number.reserve"] = {"state": lag_to}
        c.last["battery"]["t"] = time.time() - 120
        asyncio.run(c.tick())
    return c, ha


def test_own_old_value_is_lag(monkeypatch):
    c, ha = _run(monkeypatch, "85")
    assert ha.states["number.reserve"]["state"] == "84"  # still set again
    assert c.watch_checks() == []


def test_a_strange_value_still_warns(monkeypatch):
    c, _ = _run(monkeypatch, "20")
    assert [x["key"] for x in c.watch_checks()] == ["other_control"]
