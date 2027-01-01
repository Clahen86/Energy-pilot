"""#455: Growatt's "VPP Status" (the inverter's VPP controller) is off or "unknown" after a restart: every command was
confirmed and nothing happened. Turned on before a command, only when it isn't on (EEPROM), put back on letting go."""
import asyncio
import time
from types import SimpleNamespace

import pytest

from energy_pilot import control
from energy_pilot.adapters import PROFILES
from energy_pilot.control import Controller

P = PROFILES["solax_modbus_growatt"]
E = "select.min_vpp_vpp_status"
RC = "select.min_vpp_vpp_remote_control"


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    async def now(_s):
        return None
    monkeypatch.setattr(control.asyncio, "sleep", now)


def _ctl(state, takes=True, model="MIN3000TL-XH", snap=None):
    c = Controller.__new__(Controller)
    c.sent = []
    c.ha = SimpleNamespace(states={E: {"state": state}, RC: {"state": "Enabled"}}, config={})

    async def call(domain, service, data, **kw):
        c.sent.append((data["entity_id"], data.get("option")))
        if takes:
            c.ha.states[data["entity_id"]]["state"] = data["option"]
    c.ha.call_service = call
    c.ov = SimpleNamespace(settings={"control": {"battery": "control"}, "owner_settings": {"battery": snap} if snap else {}})
    c.ov.save = lambda d: c.ov.settings.update(d)
    c.model, c.bat_info = model, {}
    c._pool = lambda part: [E, RC]
    c._leaves = lambda part: False
    return c


def _on(c, intent="charge"):
    return asyncio.run(c._ensure_on("battery", P, intent))


@pytest.mark.parametrize("state", ["unknown", "Disabled"])
def test_turned_on_when_it_is_not(state):
    c = _ctl(state)
    assert _on(c) is True and c.sent == [(E, "Enabled")]
    assert _on(c) is False and len(c.sent) == 1  # on now: never written again


@pytest.mark.parametrize("state", ["Enabled", "unavailable"])
def test_left_alone(state):
    c = _ctl(state)
    assert _on(c) is False and c.sent == []


def test_not_for_normal_nor_on_a_wit_nor_when_missing():
    c = _ctl("Disabled")
    assert _on(c, "normal") is False
    c._pool = lambda part: [RC]
    assert _on(c) is False and c.sent == []
    c = _ctl("Disabled", model="Growatt WIT 8000-HU")
    assert _on(c) is False and c.sent == []


def test_one_that_never_shows_on_is_not_worn_out(monkeypatch):
    c, now = _ctl("unknown", takes=False), [time.time()]
    monkeypatch.setattr(control.time, "time", lambda: now[0])
    for _ in range(24 * 60):  # a day, every minute
        _on(c)
        now[0] += 60
    assert len(c.sent) <= 4


def test_the_owners_disabled_is_put_back_but_unknown_is_not():
    c = _ctl("Disabled", snap={"values": {RC: "Disabled"}, "order": [RC]})
    _on(c)
    s = c.ov.settings["owner_settings"]["battery"]
    assert s["values"] == {RC: "Disabled", E: "Disabled"} and s["order"] == [RC, E]
    c = _ctl("unknown", snap={"values": {RC: "Disabled"}, "order": [RC]})
    _on(c)
    assert E not in c.ov.settings["owner_settings"]["battery"]["values"]


def test_keep_alive_turns_it_on_and_sends_the_command_again():
    c = _ctl("unknown")
    c.bat_parts, c.testing, c._gone, c.log = (lambda: []), set(), {}, {}
    c._prof, c.blocked, c.axle_hold = (lambda p: P), (lambda p: None), (lambda p: False)
    t = time.time()
    c.last = {"battery": {"t": t, "planned": t, "intent": "charge", "mode": "control", "result": "ok", "calls": [
        {"domain": "select", "service": "select_option", "data": {"entity_id": RC, "option": "Enabled"}}]}}
    asyncio.run(c.keep())
    assert c.sent == [(E, "Enabled"), (RC, "Enabled")]
    asyncio.run(c.keep())
    assert len(c.sent) == 2  # all well: nothing more


def test_it_is_not_one_of_the_commands_written_on_time():
    import re
    for intent in ("normal", "hold", "charge", "export"):
        assert not any(re.search(s[0], E) for s in P[intent])
