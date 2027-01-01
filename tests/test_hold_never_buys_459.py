"""#459 (Fox ESS): the self-test "mended" hold into Force Charge - it never discharged, so it passed - and the battery then
bought power at the day's price whenever it was to rest. Also #460/#461: the same test on a floor and a turned sensor."""
import json
from types import SimpleNamespace

import pytest

from energy_pilot import selftest as S
from energy_pilot.control import Controller, safe_shared_fix
from test_selftest import NUM, OPTS, SEL, STEPS, make, run
from test_stale_fix import _ctl, _sel


def _res(store):
    return {r["step"]: (r["result"], r.get("why")) for r in store["selftest"]["results"]}


def test_a_hold_is_never_made_a_charge_also_one_saved_before():
    assert not safe_shared_fix("hold", "Self Use", "Force Charge") and not safe_shared_fix("normal", "Self Use", "Grid Charge")
    assert safe_shared_fix("hold", "Self Use", "Battery Hold") and safe_shared_fix("charge", "Force Charge", "Grid Charge")
    ctl = _ctl({"hold": {"select.work_mode": {"from": "Self Use", "to": "Force Charge"}}})
    assert ctl._fixed("battery", "hold", _sel("Self Use"))[0]["data"]["option"] == "Self Use"


def test_a_hold_that_buys_fails():
    assert S._expect("hold", {"battery": 4800, "grid": 5200, "pv": 0, "house": 300}, {}) is False
    assert S._expect("hold", {"battery": 2000, "grid": 0, "pv": 2500, "house": 300}, {}) is True  # the sun fills it
    assert S._expect("hold", {"battery": 2000, "grid": 9000, "pv": 2500, "house": 300}, {}) is True  # ... beside a car
    assert S._expect("hold", {"battery": 140, "grid": 900, "pv": 0, "house": 700}, {}) is True


def test_the_self_test_does_not_mend_hold_into_charging():
    t, _inv, store = make({"Self Use": 0, "Battery Hold": -900, "Force Charge": 900, "Force Discharge": -800}, OPTS, STEPS)
    run(t)
    fx = ((store.get("profile_fixes") or {}).get("battery") or {}).get("hold") or {}
    assert "Charge" not in json.dumps(fx)


FLOOR = {**STEPS, "hold": [(r"select\..*work_mode$", "select", "Self Use"), (r"number\..*power$", "number", "{soc_hold}")]}


def _floor(reaches, monkeypatch):
    """A battery that runs on until the floor the hold set (2 under its level)."""
    monkeypatch.setattr(S, "HOLD_MAX_S", 0.6)
    monkeypatch.setattr(S, "HOLD_AFTER_S", 0.3)
    t, inv, store = make({"Force Charge": 900, "Force Discharge": -800}, OPTS, FLOOR)
    level, n = [50.0], [0]

    def flow():
        opt, num = inv.states[SEL]["state"], float(inv.states[NUM]["state"])
        b = {"Force Charge": 900, "Force Discharge": -800}.get(opt, 0)
        if opt == "Self Use" and num == 48:
            n[0] += 1
            if reaches and n[0] > 60:
                level[0] = 48.0
            b = -3500 if level[0] > 48 else 0
        return {"battery": b, "grid": b if opt != "Self Use" else 0, "soc": level[0], "has": {"battery": True}, "plug": False}
    t.ov.flow = flow
    return t, store


def test_hold_waits_for_the_battery_to_reach_its_floor_460(monkeypatch):
    t, store = _floor(True, monkeypatch)
    run(t)
    assert _res(store)["hold"][0] == "ok"


def test_hold_not_reached_is_no_fault_and_tries_no_other_mode_460(monkeypatch):
    t, store = _floor(False, monkeypatch)
    run(t)
    assert _res(store)["hold"] == ("skipped", "hold_level") and not store.get("profile_fixes")


def test_a_charge_read_backwards_is_found_while_it_charges_461():
    t, inv, store = make({}, OPTS, STEPS)
    n = [0]
    store["battery_sign"] = 1

    def flow():
        b = 0
        if inv.states[SEL]["state"] == "Force Charge":
            n[0] += 1
            b = 3650 if n[0] < 30 else 0  # soon at the test's level: it stands still
        elif inv.states[SEL]["state"] == "Force Discharge":
            b = -800
        return {"battery": -b * store["battery_sign"], "grid": 250 + b, "house": 330, "pv": 86, "soc": 11, "has": {"battery": True}, "plug": False}
    t.ov.flow, t.ov.battery_sign, t.ov.role = flow, lambda: store["battery_sign"], lambda r: "sensor.ct"
    run(t)
    r = next(x for x in store["selftest"]["results"] if x["step"] == "charge")
    assert r["result"] == "fixed" and store["battery_sign"] == -1


def test_a_real_discharge_is_not_read_as_backwards():
    assert not S._charges_backwards({"battery": -3500, "grid": 0, "house": 3600, "pv": 10})
    assert not S._charges_backwards({"battery": -1000, "grid": 2450, "house": 3460, "pv": 0})
    assert S._charges_backwards({"battery": -3657, "grid": 4130, "house": 336, "pv": 86})


SW = "switch.fox1_mode_scheduler"


def _g(h1, m1, h2, m2, on=1, mode="ForceCharge"):
    return {"enable": on, "startHour": h1, "startMinute": m1, "endHour": h2, "endMinute": m2, "workMode": mode, "extraParam": {"maxSoc": 100}}


OWN = [_g(0, 0, 5, 29), _g(5, 30, 23, 29, mode="SelfUse")]


def _fox(groups, state="on", fail=False):
    c = Controller.__new__(Controller)
    sent = []
    attrs = {} if groups is None else {"scheduler_groups": groups}
    states = {SW: {"state": state, "attributes": attrs}}

    async def call(domain, service, data):
        sent.append((service, data))
        if service == "set_schedule":
            if fail:
                raise RuntimeError("no")
            states[SW]["attributes"]["scheduler_groups"] = data["groups"]
        else:
            states[SW]["state"] = service[5:]
    c.ha = SimpleNamespace(states=states, call_service=call, config={})
    c.ov = SimpleNamespace(settings={})
    c.ov.save = c.ov.settings.update
    c.entities, c.last, c.testing, c.battery_serial = {"battery": [SW], "car": []}, {}, set(), "SN1"
    c.profile_key = lambda *a: "foxess"
    c._pool = lambda *a: [SW]
    return c, states, sent


def _restore(c, saved):
    import asyncio
    t = S.SelfTest(c, c.ov)
    t._mem = saved
    orig = asyncio.sleep
    from energy_pilot import control as C
    C.asyncio.sleep = lambda *_a: orig(0)
    try:
        asyncio.run(t._restore())
    finally:
        C.asyncio.sleep = orig
    return c.ov.settings["selftest"]["restored"]


@pytest.mark.parametrize("state", ["on", "off"])
def test_the_owners_fox_times_come_back_before_the_switch_461(state):
    c, states, sent = _fox([*OWN, _g(0, 0, 0, 0, on=0)], state)
    t = S.SelfTest(c, c.ov)
    saved = {SW: state, **t._fox_snapshot(["battery"])}
    states[SW] = {"state": "off", "attributes": {"scheduler_groups": [_g(13, 0, 16, 15)]}}  # the test's own
    r = _restore(c, saved)
    assert [s for s, _ in sent][:2] == ["set_schedule", f"turn_{state}"]
    assert states[SW]["attributes"]["scheduler_groups"] == OWN and states[SW]["state"] == state and not r["left"]


@pytest.mark.parametrize("groups, fail", [(None, False), (OWN, True)])
def test_times_that_cannot_come_back_leave_the_scheduler_off_and_said(groups, fail):
    c, states, _sent = _fox(groups, "on", fail)
    saved = {SW: "on", **S.SelfTest(c, c.ov)._fox_snapshot(["battery"])}
    states[SW] = {"state": "off", "attributes": {} if groups is None else {"scheduler_groups": [_g(13, 0, 16, 15)]}}
    r = _restore(c, saved)
    assert states[SW]["state"] == "off" and r["left"] == [{"entity": SW, "value": "on"}]


def test_the_hand_back_writes_the_owners_times_first():
    import asyncio
    c, states, _sent = _fox(list(OWN))
    c._owned_controls = lambda p: [(SW, "switch")]
    c.regs_for = lambda p: None
    c.profile_steps = lambda *a: {}
    c.service_fields = {}
    asyncio.run(c._owner_snapshot("battery"))
    states[SW] = {"state": "on", "attributes": {"scheduler_groups": [_g(13, 0, 16, 15)]}}
    calls = c._owner_back("battery")
    assert [x["service"] for x in calls] == ["set_schedule", "turn_on"] and calls[0]["data"]["groups"] == OWN
