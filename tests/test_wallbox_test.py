"""Wallbox (HA core): its pause_resume is "on" while it waits for the car, and gone while the charger is locked."""
from types import SimpleNamespace

from energy_pilot.control import Controller
from energy_pilot.selftest import SelfTest


def _ctl(states, reg=None, car=()):
    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(states=states)
    c._ent_reg, c.entities = reg or {}, {"car": list(car)}
    return c


def test_resume_is_sent_when_forced_though_the_switch_says_on():
    import asyncio

    c = _ctl({"switch.wb_pause_resume": {"state": "on"}, "switch.plug": {"state": "on"}})
    seen = []

    async def fresh(todo):
        seen.extend(todo)
        return []  # stop there: only what would be sent is looked at

    c._fresh_bits = fresh
    calls = [{"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.wb_pause_resume"}},
             {"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.plug"}}]
    try:
        asyncio.run(c._send(calls, force=True))
    except Exception:  # noqa: BLE001 - the rest of the send isn't set up here
        pass
    assert [x["data"]["entity_id"] for x in seen] == ["switch.wb_pause_resume"]  # the plug already on: not again


def test_a_locked_charger_is_told():
    reg = {"switch.wb_pause_resume": {"device_id": "wb"}, "lock.wb_lock": {"device_id": "wb"}, "lock.front_door": {"device_id": "door"}}
    t = SelfTest.__new__(SelfTest)
    t.ctl = _ctl({"lock.wb_lock": {"state": "locked"}, "lock.front_door": {"state": "locked"}}, reg, ["switch.wb_pause_resume"])
    assert t._charger_locked() is True
    t.ctl = _ctl({"lock.wb_lock": {"state": "unlocked"}, "lock.front_door": {"state": "locked"}}, reg, ["switch.wb_pause_resume"])
    assert t._charger_locked() is False  # the front door isn't the charger
