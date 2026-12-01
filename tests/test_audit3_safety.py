"""Audit 3 (2026-12-01), safety: a failing step never keeps the last forced order alive, letting go works without a
plan and during an Axle event, a kW power change is never taken as "the same", every battery gets the guard's rules,
the test puts time windows back, and a water heater isn't left off when Energy Pilot lets go."""
import asyncio
import time
from datetime import datetime
from types import SimpleNamespace

from energy_pilot import selftest as S
from energy_pilot.control import Controller


def _ctl(states=None):
    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(states=states or {}, config={})
    return c


def test_a_kw_power_change_is_written():
    c = _ctl({"number.force_charge_power": {"state": "1.5", "attributes": {"step": 0.1}}})
    call = {"domain": "number", "service": "set_value", "data": {"entity_id": "number.force_charge_power", "value": 1.0}}
    assert c._matches(call) is False
    c.ha.states["number.force_charge_power"]["state"] = "1.0"
    assert c._matches(call) is True
    w = _ctl({"number.x_power": {"state": "2990", "attributes": {}}})  # watts without a step: rounding is the same
    assert w._matches({"domain": "number", "service": "set_value", "data": {"entity_id": "number.x_power", "value": 2990.4}}) is True


def test_keep_alive_stops_for_an_order_not_confirmed():
    c = _ctl()
    sent = []
    c.ov = SimpleNamespace(settings={"control": {"battery": "control"}})
    c.bat_parts = lambda: []
    c.testing = set()
    c._prof = lambda part: {"reassert_s": 60}
    c.blocked = lambda part: None
    c._gone = {}
    c.log, c.__dict__["resent"] = {}, {}
    c._note_resent = lambda part, why: None

    async def send(*a, **k):
        sent.append(a)
        return "ok"
    c._send_kept = send
    c._send = send
    old = time.time() - 2000
    c.last = {"battery": {"t": old, "planned": old, "intent": "charge", "mode": "control", "result": "ok", "calls": []}}
    asyncio.run(c.keep())
    assert sent == []  # the round hasn't wanted it for 15 minutes: not renewed
    c.last["battery"]["planned"] = time.time()
    asyncio.run(c.keep())
    assert sent  # wanted now: kept alive


def test_let_go_in_an_axle_event_and_a_hand_back_waits_for_its_end():
    c = _ctl()
    c.ov = SimpleNamespace(settings={"control": {"battery": "control"}}, save=lambda d: c.ov.settings.update(d))
    c.axle_off = True
    sent = []

    async def send(*a, **k):
        sent.append(a)
        return "ok"
    c._send = send
    asyncio.run(c._hand_back_or_later("battery", [{"domain": "select", "service": "select_option", "data": {}}], None))
    assert sent == [] and c.ov.settings["hand_back_due"]["battery"]["calls"]  # sent when the event ends


def test_the_test_puts_time_windows_back():
    calls = S.SelfTest._restore_calls({"time.sofar_timed_charge_start": "02:00:00"})
    assert calls == [{"domain": "time", "service": "set_value", "data": {"entity_id": "time.sofar_timed_charge_start", "time": "02:00:00"}}]


def test_a_heater_rested_by_us_is_switched_on_in_shadow():
    from energy_pilot.things import Things
    t = Things.__new__(Things)
    t._sent, t.state = {}, {}
    t.st = lambda tid: t.state.setdefault(tid, {"off_by_us": True})
    t._in_off = lambda tid, now: True
    t.water_temp = lambda th, st: None
    t._rested_h = lambda tid, now: 0
    called = []

    class HA:
        states = {"switch.tank": {"state": "off"}}

        async def call_service(self, d, s, data):
            called.append((s, data["entity_id"]))
    asyncio.run(t._tick_heater(HA(), {"id": "h", "switch": "switch.tank"}, datetime.now(), act=False))
    assert called == [("turn_on", "switch.tank")] and t.state["h"]["off_by_us"] is False


def test_the_test_puts_a_selling_setpoint_back_for_normal():
    """#87 (Victron): after the export step the grid setpoint stayed at -4700, so normal still sold."""
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(states={"number.ess_ac_grid_setpoint": {"state": "-4700"}}, config={})
    c.ov = SimpleNamespace(settings={}, save=lambda d: c.ov.settings.update(d))
    c.profile_key = lambda part: "victron"
    c._pool = lambda part: ["number.ess_ac_grid_setpoint"]
    calls = c._restore("battery", "normal")
    assert calls == [{"domain": "number", "service": "set_value", "data": {"entity_id": "number.ess_ac_grid_setpoint", "value": 0}}]


def test_letting_go_never_sells_or_stops_charging():
    """#86 (Victron): the owner's values held Energy Pilot's own -5500 W setpoint and a charge limit of 0."""
    from energy_pilot.control import Controller
    calls = [{"domain": "number", "service": "set_value", "data": {"entity_id": "number.ess_maximum_charge_power", "value": 0}},
             {"domain": "switch", "service": "turn_off", "data": {"entity_id": "switch.ess_force_charge"}},
             {"domain": "number", "service": "set_value", "data": {"entity_id": "number.ess_ac_grid_setpoint", "value": -5500}}]
    out = Controller._safe_back(calls)
    assert [c["data"]["entity_id"] for c in out] == ["switch.ess_force_charge", "number.ess_ac_grid_setpoint"]
    assert out[1]["data"]["value"] == 0
    assert Controller._owner_values({"values": {"number.ess_ac_grid_setpoint": "-5500", "number.ess_maximum_charge_power": "0",
                                                "select.mode": "Optimised"}}) == {"select.mode": "Optimised"}


def test_a_switch_already_on_is_not_turned_on_again_when_forced():
    """#88 (OCPP): "charge control" turned on again while charging is a remote start the charger refuses."""
    import asyncio as _a
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    sent = []

    class HA:
        states = {"switch.charger_charge_control": {"state": "on"}, "number.charger_maximum_current": {"state": "32", "attributes": {"step": 1}}}

        async def call_service(self, d, s, data):
            sent.append((s, data["entity_id"]))
    c.ha, c.ov = HA(), SimpleNamespace(settings={})
    async def fresh(calls):
        return calls
    c._fresh_bits = fresh
    calls = [{"domain": "number", "service": "set_value", "data": {"entity_id": "number.charger_maximum_current", "value": 6}},
             {"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.charger_charge_control"}}]

    async def fast(*_a, **_k):
        return None
    import energy_pilot.control as C
    old = C.asyncio.sleep
    C.asyncio.sleep = fast
    try:
        _a.run(c._send(calls, force=True))
    finally:
        C.asyncio.sleep = old
    assert ("turn_on", "switch.charger_charge_control") not in sent and ("set_value", "number.charger_maximum_current") in sent


def test_a_session_in_minutes_is_no_energy():
    from energy_pilot import chargers
    assert chargers.session({"sensor.t": {"state": "4", "attributes": {"unit_of_measurement": "min"}}}, "sensor.t", None) is None
