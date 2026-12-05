"""A heat pump told when power is cheap (heatpump.py) - #109, a Vitocal 250-A on two Shelly relays."""

import asyncio
from datetime import datetime, timedelta, timezone

from energy_pilot import heatpump as hp
from energy_pilot.things import Things

T0 = datetime(2026, 6, 1, 11, 0, tzinfo=timezone.utc)
REG = [{"entity_id": "switch.wp_sg_2", "platform": "shelly", "device_id": "dev1", "unique_id": "aa-switch:1"},
       {"entity_id": "switch.wp_sg_1", "platform": "shelly", "device_id": "dev1", "unique_id": "aa-switch:0"}]


class HA:
    def __init__(self, states):
        self.states = states
        self.calls = []

    async def call_service(self, domain, service, data, response=False):
        self.calls.append((domain, service, dict(data)))
        if domain == "shelly":
            self.states["switch.wp_sg_2" if data["params"]["id"] == 1 else "switch.wp_sg_1"] = {"state": "on"}
        elif service == "turn_off":
            self.states[data["entity_id"]] = {"state": "off"}
        elif service == "turn_on":
            self.states[data["entity_id"]] = {"state": "on"}


def _hours(price=0.3, sell=0.05, house=0.5, n=24):
    return [{"start": T0.replace(minute=0) + timedelta(hours=i - 1), "length": 1.0, "price": price, "sell": sell, "house": house} for i in range(n)]


def _run(pump, ha, t, s, start, minutes, ctx, live=True, step=30):
    now = start
    while now < start + timedelta(minutes=minutes):
        asyncio.run(pump.tick(ha, t, s, now, ctx, live, REG, step))
        now += timedelta(seconds=step)
    return now


def _thing(**kw):
    return {"id": "hp1", "kind": "heatpump", "switch": "switch.wp_sg_2", "lock": "switch.wp_sg_1", "confirmed": True, **kw}


def test_found_by_its_names_and_the_boost_contact_guessed():
    states = {"switch.wp_sg_ready_input_1": {"state": "off"}, "switch.wp_sg_ready_input_2": {"state": "off"},
              "switch.kitchen_plug": {"state": "off"}, "button.vitocal_activate_onetimecharge": {"state": "unknown"}}
    reg = [{"entity_id": e, "device_id": "pump" if "sg" in e else "vicare" if "vitocal" in e else "k"} for e in states]
    got = hp.find(reg, {"pump": {"name": "Wärmepumpe SG"}, "vicare": {"name": "Vitocal"}}, states, set(), [])
    assert [c["lever"] for c in got] == ["sg", "dhw"]
    assert got[0]["switch"] == "switch.wp_sg_ready_input_2" and got[0]["lock"] == "switch.wp_sg_ready_input_1"
    assert got[1]["switch"] == "button.vitocal_activate_onetimecharge"
    assert hp.find(reg, {}, states, set(), ["pump", "vicare"]) == []  # said no: never again


def test_runs_on_the_sun_with_the_shellys_own_timer_and_ends_by_itself():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}, "switch.wp_sg_1": {"state": "off"}})
    pump.rand = lambda: 0.9  # no holdback
    s, t = {}, _thing()
    ctx = {"grid": -2000, "bat": 0, "house": 800, "temp": 12, "hours": _hours(), "price": 0.3, "sell": 0.05}
    asyncio.run(pump.tick(ha, t, s, T0 - timedelta(seconds=30), ctx, True, REG))  # (the first round after a start)
    _run(pump, ha, t, s, T0, 6, ctx)
    sh = [c for c in ha.calls if c[0] == "shelly"]
    assert sh and sh[0][2]["command"] == "Switch.Set" and sh[0][2]["params"] == {"id": 1, "on": True, "toggle_after": hp.MAX_ON_S}
    assert s["mode"] == "boost" and s["by_us"]
    assert not any(c[2].get("entity_id") == "switch.wp_sg_1" and c[1] == "turn_on" for c in ha.calls)  # the other contact: never
    now = _run(pump, ha, t, s, T0 + timedelta(minutes=6), 60, ctx)  # sun all along: ends at the hour anyway
    assert s["mode"] is None and s["why"] == "max" and ha.states["switch.wp_sg_2"]["state"] == "off"
    _run(pump, ha, t, s, now, 10, ctx)
    assert s["mode"] is None  # rests in Normal before the next


def test_ends_when_buying_after_its_least_time_and_waits_in_the_cold():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}})
    pump.rand = lambda: 0.9
    s, t = {}, _thing(lock=None)
    ctx = {"grid": -2000, "bat": 0, "house": 800, "temp": 12, "hours": _hours()}
    _run(pump, ha, t, s, T0, 6, ctx)
    assert s["mode"] == "boost"
    buy = {**ctx, "grid": 800}
    _run(pump, ha, t, s, T0 + timedelta(minutes=6), 8, buy)
    assert s["mode"] == "boost"  # not before its 15 minutes
    _run(pump, ha, t, s, T0 + timedelta(minutes=14), 8, buy)
    assert s["mode"] is None and s["end_mode"] == "boost" and ha.states["switch.wp_sg_2"]["state"] == "off"
    s2 = {}
    _run(pump, HA({"switch.wp_sg_2": {"state": "off"}}), t, s2, T0, 10, {**ctx, "temp": 1})
    assert s2.get("mode") is None and s2["why"] == "cold"


def test_shadow_switches_nothing_and_measures_nothing():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}})
    s = {}
    _run(pump, ha, _thing(lock=None), s, T0, 8, {"grid": -2000, "bat": 0, "house": 800, "temp": 12, "hours": _hours()}, live=False)
    assert ha.calls == [] and s["mode"] == "boost" and not s.get("by_us") and not s.get("open")
    assert hp.HeatPump().view(_thing(), s, T0, REG)["status"] == "would"


def test_a_restart_while_on_switches_it_off_at_once():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "on"}})
    s = {"mode": "boost", "since": T0.isoformat(), "by_us": True}
    asyncio.run(pump.tick(ha, _thing(lock=None), s, T0 + timedelta(minutes=2), {"grid": -2000, "hours": _hours()}, True, REG))
    assert ha.states["switch.wp_sg_2"]["state"] == "off" and s["mode"] is None and s["why"] == "restart"


def test_a_switch_that_cant_turn_itself_off_is_not_used_for_real():
    pump, ha = hp.HeatPump(), HA({"switch.relay": {"state": "off"}})
    s, t = {}, _thing(switch="switch.relay", lock=None)
    _run(pump, ha, t, s, T0, 8, {"grid": -2000, "bat": 0, "house": 800, "temp": 12, "hours": _hours()})
    assert ha.calls == [] and s["why"] == "need_timer"
    s = {}
    pump.rand = lambda: 0.9
    _run(pump, ha, {**t, "auto_off_ok": True}, s, T0, 8, {"grid": -2000, "bat": 0, "house": 800, "temp": 12, "hours": _hours()})
    assert ("homeassistant", "turn_on", {"entity_id": "switch.relay"}) in ha.calls


def test_one_in_four_is_held_back_and_measured_against():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}})
    pump.rand = lambda: 0.1  # a holdback
    s = {}
    ctx = {"grid": -2000, "bat": 0, "house": 800, "temp": 12, "hours": _hours()}
    _run(pump, ha, _thing(lock=None), s, T0, 6, ctx)
    assert s["mode"] == "hold" and ha.calls == [] and s["open"][0]["kind"] == "hold"
    _run(pump, ha, _thing(lock=None), s, T0 + timedelta(minutes=6), 4 * 60 + 5, ctx)
    ev = s["events"][0]
    assert ev["kind"] == "hold" and abs(ev["during"] - 0.3) < 0.02 and abs(ev["after"] - 0.9) < 0.05  # 0.3 kW over the forecast


def _events(n, days, add=1.0, save=0.8, noise=0.0):
    out = []
    for i in range(n):
        d = (T0 + timedelta(days=i % days)).isoformat()
        j = noise * ((i % 3) - 1)
        out.append({"t0": d, "kind": "boost", "during": add + j, "after": -save + j, "pd": 0.05, "pa": 0.4})
        out.append({"t0": d, "kind": "hold", "during": 0.0 - j, "after": 0.0 + j, "pd": 0.05, "pa": 0.4})
    return out


def test_cheap_hours_unlock_only_when_measured_well_enough():
    assert not hp.cheap_ok(hp.learned({"events": _events(10, 10)}))  # too few
    assert not hp.cheap_ok(hp.learned({"events": _events(25, 5)}))  # too few days
    lr = hp.learned({"events": _events(25, 12, noise=0.1)})
    assert lr["ok"] and hp.cheap_ok(lr) and 0.6 < hp.keeps(lr) <= 0.8
    assert not hp.cheap_ok(hp.learned({"events": _events(25, 12, save=0.0, noise=0.3)}))  # saves nothing: never
    sv = hp.savings({"events": _events(25, 12, noise=0.1)}, lr)
    assert sv and sv["lo"] <= sv["mid"] <= sv["hi"] and sv["mid"] > 0


def test_a_contact_that_turns_the_pump_down_is_stopped_and_the_owner_asked():
    """Less use once can be a dryer finishing - only several boosts in a row say it is the pause contact."""
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}})
    pump.rand = lambda: 0.9
    s, t = {}, _thing(lock=None)
    ctx = {"grid": -2000, "bat": 0, "house": 1500, "temp": 12, "hours": _hours()}
    now = T0
    for k in range(hp.REVERSE_N):
        now = _run(pump, ha, t, s, now, 6, ctx)
        assert s["mode"] == "boost", k
        now = _run(pump, ha, t, s, now, 16, {**ctx, "house": 700, "grid": -2800})
        if k < hp.REVERSE_N - 1:
            assert not s.get("blocked") and s["mode"] == "boost"
            now = _run(pump, ha, t, s, now, 4 * 60, {**ctx, "grid": 300})  # its hour and the measurement after - no sun meanwhile
    assert s["blocked"] == "reverse" and s["mode"] is None and ha.states["switch.wp_sg_2"]["state"] == "off"
    s2 = {}
    _run(pump, ha, t, s2, now + timedelta(hours=2), 30, ctx)
    assert not s2.get("blocked")


def test_forced_run_on_the_pumps_own_state_stops_at_once():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}, "sensor.wp_sg_ready_state": {"state": "2"}})
    pump.rand = lambda: 0.9
    s, t = {}, _thing(lock=None, readback="sensor.wp_sg_ready_state")
    ctx = {"grid": -2000, "bat": 0, "house": 1500, "temp": 12, "hours": _hours()}
    _run(pump, ha, t, s, T0, 6, ctx)
    ha.states["sensor.wp_sg_ready_state"] = {"state": "4"}
    _run(pump, ha, t, s, T0 + timedelta(minutes=6), 16, ctx)
    assert s["blocked"] == "forced" and ha.states["switch.wp_sg_2"]["state"] == "off"
    s3 = {}
    ha.states["sensor.wp_sg_ready_state"] = {"state": "2"}
    _run(pump, ha, t, s3, T0 + timedelta(hours=3), 6, ctx)
    ha.states["sensor.wp_sg_ready_state"] = {"state": "3"}
    _run(pump, ha, t, s3, T0 + timedelta(hours=3, minutes=6), 16, ctx)
    assert s3["verify"] == "ok" and not s3.get("blocked")


def test_no_pause_unless_asked_and_shown_to_pay():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}, "switch.wp_sg_1": {"state": "off"}})
    dear = _hours(price=0.3)
    for h in dear:
        if h["start"] == T0:
            h["price"] = 0.9
    ctx = {"grid": 1500, "bat": 0, "house": 1500, "temp": 10, "hours": dear}
    s = {"events": _events(25, 12, noise=0.1)}
    _run(pump, ha, _thing(), s, T0, 5, ctx)
    assert s.get("mode") is None  # not asked
    _run(pump, ha, _thing(lockout=True), s, T0, 5, {**ctx, "temp": 2})
    assert s.get("mode") is None  # cold: never
    _run(pump, ha, _thing(lockout=True), s, T0, 5, ctx)
    assert s["mode"] == "lock" and any(c[0] == "shelly" for c in ha.calls)


def test_things_ticks_it_on_its_own_switch_and_stop_works():
    th = Things({})
    th.registry = REG
    th.hp.rand = lambda: 0.9
    th.hours_now = _hours()
    ha = HA({"switch.wp_sg_2": {"state": "off"}})
    st = {"things": [_thing(lock=None, live=True)]}
    now = T0
    for _ in range(14):
        asyncio.run(th.tick(ha, st, now, 0.3, 0.05, -2000, act=False, flow={"battery": 0, "house": 800}, temp=12))
        now += timedelta(seconds=30)
    assert th.st("hp1")["mode"] == "boost" and th.st("hp1")["by_us"]  # its own control, even with the battery in shadow
    th.arm("hp1", False, "heatpump")
    asyncio.run(th.tick(ha, st, now, 0.3, 0.05, -2000, act=False, flow={"battery": 0, "house": 800}, temp=12))
    assert th.st("hp1")["mode"] is None and ha.states["switch.wp_sg_2"]["state"] == "off"
    v = th.view(st, now)[0]
    assert v["kind"] == "heatpump" and v["hp"]["confirmed"]


def test_offered_in_things_to_check_and_a_relay_waits_for_the_owner():
    from types import SimpleNamespace

    from energy_pilot import checks
    from energy_pilot.engine import Battery

    cand = {"device": "pump", "kind": "heatpump", "name": "WP", "icon": "heatpump", "lever": "sg", "switch": "switch.wp_sg_2", "lock": "switch.wp_sg_1"}
    th = Things({})
    ov = SimpleNamespace(settings={}, flow=lambda: {"soc": 50}, role=lambda r: None, ha=SimpleNamespace(states={}, config={}),
                         controller=SimpleNamespace(registry=[], mode=lambda p: "shadow", thing_candidates=[cand]))
    eng = SimpleNamespace(ov=ov, ha=ov.ha, batt_learn=SimpleNamespace(capacity=lambda: None), ev_detected=None,
                          grid_peak=SimpleNamespace(kw=lambda: None), things=th)
    got = [c for c in checks.run(eng, [], Battery(), None, 0.0) if c["key"] == "heatpump_found"]
    new = got[0]["fix"]["things"][0]
    assert new["kind"] == "heatpump" and new["confirmed"] is False and "mode" not in new
    ov.settings = {"things": [{**new, "switch": "switch.relay", "lock": None, "confirmed": True, "live": True}]}
    ov.controller.thing_candidates = []
    keys = [c["key"] for c in checks.run(eng, [], Battery(), None, 0.0)]
    assert "heatpump_timer" in keys  # live, but its contact can't switch itself off


def test_boost_hours_are_not_learned_as_the_house():
    from types import SimpleNamespace

    from energy_pilot.engine import Engine

    th = Things({})
    th.st("hp1")["hours"] = [T0.isoformat()]
    eng = SimpleNamespace(ov=SimpleNamespace(settings={"things": [{"id": "hp1", "kind": "heatpump"}]}), things=th)
    rows = [(T0, 2.0), (T0 + timedelta(hours=1), 1.0)]
    assert Engine._without_boosts(eng, rows) == rows[1:]


def _sun():
    return {"grid": -2000, "bat": 0, "house": 800, "temp": 12, "hours": _hours()}


def test_never_both_contacts_and_not_with_the_other_unknown():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}, "switch.wp_sg_1": {"state": "unavailable"}})
    pump.rand = lambda: 0.9
    s = {}
    _run(pump, ha, _thing(), s, T0, 8, _sun())
    assert not ha.calls  # the pause contact unknown: no boost
    ha.states["switch.wp_sg_1"] = {"state": "off"}
    _run(pump, ha, _thing(), s, T0 + timedelta(minutes=8), 6, _sun())
    assert s["mode"] == "boost"
    ha.states["switch.wp_sg_1"] = {"state": "on"}  # someone else closes the other contact: 1/1 - let go at once
    _run(pump, ha, _thing(), s, T0 + timedelta(minutes=14), 1, _sun())
    assert s["mode"] is None and s["end_mode"] == "boost" and ha.states["switch.wp_sg_2"]["state"] == "off"


def test_other_wiring_or_a_removed_pump_switches_the_old_contact_off():
    th = Things({})
    th.registry = REG
    th.hp.rand = lambda: 0.9
    th.hours_now = _hours()
    ha = HA({"switch.wp_sg_2": {"state": "off"}, "switch.wp_sg_1": {"state": "off"}})
    st = {"things": [_thing(lock=None, live=True)]}
    now = T0
    for _ in range(14):
        asyncio.run(th.tick(ha, st, now, 0.3, 0.05, -2000, flow={"battery": 0, "house": 800}, temp=12))
        now += timedelta(seconds=30)
    assert th.st("hp1")["by_us"]
    st = {"things": []}  # removed while on
    asyncio.run(th.tick(ha, st, now, 0.3, 0.05, -2000, flow={"battery": 0, "house": 800}, temp=12))
    assert ha.states["switch.wp_sg_2"]["state"] == "off" and not th.st("hp1")["by_us"]


def test_a_failed_shelly_timer_is_never_replaced_by_a_plain_on():
    class Old(HA):
        async def call_service(self, domain, service, data, response=False):
            if domain == "shelly":
                raise RuntimeError("Service shelly.command not found")
            await super().call_service(domain, service, data, response)

    pump, ha = hp.HeatPump(), Old({"switch.wp_sg_2": {"state": "off"}})
    pump.rand = lambda: 0.9
    s = {}
    _run(pump, ha, _thing(lock=None), s, T0, 8, _sun())
    assert not any(c[1] == "turn_on" for c in ha.calls) and s["shelly_fail"] and s.get("by_us") is False
    assert not pump.can_expire(_thing(lock=None), "switch.wp_sg_2", REG, s)


def test_one_measured_event_at_a_time():
    pump, ha = hp.HeatPump(), HA({"switch.wp_sg_2": {"state": "off"}})
    pump.rand = lambda: 0.9
    s = {}
    _run(pump, ha, _thing(lock=None), s, T0, 2 * 60, _sun())  # still learning: no second boost within the four hours
    assert len(s["open"]) == 1 and sum(1 for c in ha.calls if c[0] == "shelly") == 1 and s["why"] == "measuring"
