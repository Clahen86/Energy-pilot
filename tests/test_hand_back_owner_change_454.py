"""#454: a SolaX Gen3 let go: its grid export limit (a changing value, no setting) was never confirmed as put back, so all
of the owner's settings - a charge time he had just set by hand too - were written over again and again."""
import asyncio
from types import SimpleNamespace

import pytest

from energy_pilot import control as C
from energy_pilot.control import Controller

START, MODE, MIN, LIMIT = ("time.sx_charge_start_1", "select.sx_charger_use_mode", "number.sx_battery_minimum_capacity",
                           "number.sx_grid_export_limit")
OWN = {START: "02:00:00", MODE: "Force Time Use", MIN: "10"}


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    real = asyncio.sleep
    monkeypatch.setattr(C.asyncio, "sleep", lambda s: real(0))


def _ctl(now, refuse=(), own=OWN):
    c = Controller.__new__(Controller)
    c.sent = []
    c.ha = SimpleNamespace(states={e: {"state": v} for e, v in now.items()}, config={"time_zone": "UTC"})

    async def call(domain, service, data, **_k):
        e = data.get("entity_id")
        if not e:
            return
        c.sent.append(e)
        if e not in refuse:
            c.ha.states[e]["state"] = str(data.get("option", data.get("value", data.get("time"))))
    c.ha.call_service = call
    c.ov = SimpleNamespace(settings={"control": {"battery": "shadow"}, "owner_settings": {"battery": {"at": 1, "values": dict(own)}}})
    c.ov.save = lambda d: c.ov.settings.update(d)
    c.service_fields, c.regs_for = {}, lambda p: None
    c._clamp = lambda calls: calls
    c._pool = lambda p: list(now)
    c.profile_key = lambda part="battery": "solax_modbus_gen3"
    c.axle_hold = lambda p: False
    c._leaving_parts = lambda: set()
    return c


async def _let_go(c):
    return await c._hand_back_send("battery", [], c._owner_back("battery"))


async def _again(c):
    c.ov.settings["hand_back_due"]["battery"]["next"] = 0
    c.sent.clear()
    await c.finish_hand_back()


def test_the_changing_export_limit_is_no_setting_also_in_an_old_snapshot():
    c = _ctl({START: "05:30:00", MODE: "Self Use Mode", MIN: "12", LIMIT: "-43"}, own={**OWN, LIMIT: "-244"})
    assert asyncio.run(_let_go(c)) == "ok"
    assert LIMIT not in c.sent and not c.ov.settings.get("hand_back_due")
    c.profile_steps = lambda p: C.adapters.PROFILES["solax_modbus_gen3"]
    assert LIMIT not in dict(c._owned_controls("battery")) and START in dict(c._owned_controls("battery"))


def test_a_charge_time_set_by_hand_is_left_alone():
    async def go():
        c = _ctl({START: "05:30:00", MODE: "Self Use Mode", MIN: "12"}, refuse={MIN})
        assert await _let_go(c) == "not_confirmed"
        c.ha.states[START]["state"] = "08:15:00"  # the owner
        await _again(c)
        assert START not in c.sent and MIN in c.sent and c.ha.states[START]["state"] == "08:15:00"
        await _again(c)
        assert START not in c.sent
        due = c.ov.settings["hand_back_due"]["battery"]
        assert due["left"] == [START]
        c.ha.states[MIN]["state"] = "10"
        await _again(c)
        assert c.ov.settings["hand_back_due"] == {} and c.ha.states[START]["state"] == "08:15:00"
        assert START not in c.ov.settings["owner_last"]["battery"]["values"]
    asyncio.run(go())


def test_an_inverter_that_did_not_keep_it_is_written_again():
    async def go():
        c = _ctl({START: "05:30:00", MODE: "Self Use Mode", MIN: "12"}, refuse={MIN})
        await _let_go(c)
        c.ha.states[MODE]["state"] = "Self Use Mode"  # back at what it was: not the owner's doing
        await _again(c)
        assert MODE in c.sent and c.ha.states[MODE]["state"] == "Force Time Use"
    asyncio.run(go())
