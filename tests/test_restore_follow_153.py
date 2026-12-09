"""#153: the discharge power follow mode keeps writing is not reported as a setting the test left behind."""
import asyncio
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot.selftest import SelfTest

E = "number.ve1_forceer_ontlaadvermogen"


def test_followed_power_not_left(monkeypatch):
    monkeypatch.setattr(adapters, "ALIASES", {E: "number.tk_set_discharge_power"})
    t = SelfTest.__new__(SelfTest)
    saved_state = {}

    async def send(calls, **kw):
        return "ok"

    t.ctl = SimpleNamespace(_send=send, _matches=lambda c: False, bat_parts=lambda: [], follow_on=lambda p: True,
                            profile_key=lambda p="battery": "marstek_venus", _pool=lambda p="battery": [E],
                            ha=SimpleNamespace(states={E: {"state": "120"}}))
    t.ov = SimpleNamespace(settings={"selftest": {"saved": {E: "0"}}})
    t._save = lambda **kw: saved_state.update(kw)
    asyncio.run(t._restore())
    assert saved_state["restored"]["left"] == []
