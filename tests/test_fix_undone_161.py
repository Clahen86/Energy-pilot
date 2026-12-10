"""#161: a self-test fix the inverter keeps undoing (Sungrow's "External EMS" for normal) is dropped, External EMS is
never a fix, and a setting set back over and over isn't rewritten every minute."""
import asyncio
import time

from energy_pilot import control as C
from energy_pilot.control import safe_shared_fix
from test_drift import FakeHA, ctl_with


def test_external_ems_is_never_a_fix():
    assert not safe_shared_fix("normal", "Self-consumption mode (default)", "External EMS")


def test_undone_fix_is_dropped():
    ha = FakeHA({"select.mode": {"state": "Self"}})
    c = ctl_with(ha)
    c.ov.settings["profile_fixes"] = {"battery": {"hold": {"select.mode": {"from": "Self", "to": "Hold"}}}}
    c.ov.save = lambda ch: c.ov.settings.update(ch)
    c._undo_fix("battery", "hold", ["select.mode"])
    assert c.ov.settings["profile_fixes"]["battery"]["hold"] == {}


def test_backs_off_after_many(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    ha = FakeHA({"select.mode": {"state": "Normal"}})
    c = ctl_with(ha)
    asyncio.run(c.tick())
    for _ in range(10):
        ha.states["select.mode"] = {"state": "Normal"}
        c.last["battery"]["t"] = time.time() - 120
        asyncio.run(c.tick())
    assert ha.sent.count("select.mode") == 1 + C.Controller.BACKOFF - 1
