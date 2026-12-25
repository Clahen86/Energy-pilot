"""Something else steering a battery Energy Pilot controls: its settings changed back 3 times in a day, or the battery
charging from the grid / selling for 10 minutes while the plan holds it. Energy Pilot then only follows it (blocked
"outside"), says so with one tap to take control back, and takes over again by itself 48 hours after the last sign."""

import asyncio
import time

from energy_pilot import control as C, outside


# ---------- the signs ----------

def test_three_changes_in_a_day():
    w = outside.Watch()
    assert not w.changed("battery", 0.0)
    assert not w.changed("battery", 3600.0)
    assert w.changed("battery", 7200.0)
    w2 = outside.Watch()
    for t in (0.0, 90000.0, 180000.0):  # once a day: not
        assert not w2.changed("battery", t)


def test_charging_from_the_grid_for_ten_minutes_while_held():
    w = outside.Watch()
    for i, soc in enumerate([50, 50, 51, 51, 52, 52, 53, 53, 54, 54]):
        assert not w.acts("battery", "hold", 3000.0, 3500.0, 0.0, soc, i * 60.0)
    assert w.acts("battery", "hold", 3000.0, 3500.0, 0.0, 55, 600.0)


def test_not_when_the_plan_charges_or_sells_itself():
    w = outside.Watch()
    for i in range(12):
        assert not w.acts("battery", "charge", 3000.0, 3500.0, 0.0, 50 + i, i * 60.0)
        assert not w.acts("bat2", "export", -3000.0, -3500.0, 0.0, 50 - i, i * 60.0)


def test_not_when_the_level_doesnt_follow():
    w = outside.Watch()
    for i in range(12):
        assert not w.acts("battery", "normal", -3000.0, -3500.0, 0.0, 50, i * 60.0)


def test_not_a_hybrid_storing_sun_its_ac_side_cant_pass_on():
    w = outside.Watch()
    for i in range(12):
        assert not w.acts("battery", "normal", 2000.0, 1500.0, 7000.0, 50 + i, i * 60.0)


def test_a_break_starts_over():
    w = outside.Watch()
    for i in range(6):
        w.acts("battery", "normal", -3000.0, -3500.0, 0.0, 60 - i, i * 60.0)
    w.acts("battery", "normal", -300.0, -100.0, 0.0, 54, 360.0)
    for i in range(7, 12):
        assert not w.acts("battery", "normal", -3000.0, -3500.0, 0.0, 60 - i, i * 60.0)


# ---------- the controller ----------

class FakeHA:
    def __init__(self):
        self.states, self.sent = {"select.mode": {"state": "Hold"}}, []

    async def call_service(self, domain, service, data):
        self.sent.append(data)
        self.states[data["entity_id"]] = {"state": str(data.get("option", data.get("value")))}


class Ov:
    def __init__(self):
        self.settings = {"control": {"battery": "control"}, "grid_sign": 1}
        self.f = {"soc": 50, "battery": 0.0, "grid": 0.0, "grid_measured": True}

    def flow(self):
        return self.f

    def save(self, d):
        self.settings.update(d)

    def role(self, _r):
        return None


def ctl():
    c = C.Controller.__new__(C.Controller)
    c.ha, c.last, c.log, c.drift, c.engine = FakeHA(), {}, {}, {}, None
    c.ov = Ov()
    c.profile_steps = lambda part="battery": {"normal": [], "hold": []}
    c.check = lambda part="battery": {}
    c.profile_key = lambda part="battery": "growatt"
    c.calls = lambda part, want: [{"domain": "select", "service": "select_option",
                                   "data": {"entity_id": "select.mode", "option": "Normal" if want["intent"] == "normal" else "Hold"}}]
    c._restore = lambda part, intent: []
    c.intents = lambda **_k: {"battery": {"intent": "hold", "ctx": {}}}
    return c


def run_minutes(c, monkeypatch, n, start=1_000_000.0):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    for i in range(n):
        monkeypatch.setattr(C.time, "time", lambda t=start + i * 60.0: t)
        asyncio.run(c.outside_watch())


def test_keeps_control_and_tells_why(monkeypatch):
    # #215: Energy Pilot never steps aside by itself - it keeps control and says exactly what it saw
    c = ctl()
    c.last["battery"] = {"intent": "hold", "t": 0}
    c.ov.f = {"soc": 50, "battery": -3000.0, "grid": -3500.0, "sun": 0.0, "grid_measured": True}
    socs = iter(range(60, 40, -1))
    orig = c.ov.flow
    c.ov.flow = lambda: {**orig(), "soc": next(socs)}
    run_minutes(c, monkeypatch, 12)
    d = outside.active(c.ov.settings, "battery")
    assert d and d["why"] == "behaviour" and d["act"]["kind"] == "sell" and d["act"]["kw"] == -3.0
    assert c.blocked("battery") is None and c.mode("battery") == "control"  # still in control
    assert {"entity_id": "select.mode", "option": "Normal"} not in c.ha.sent  # never let go
    chk = [x for x in c.watch_checks() if x["key"] == "outside_control"]
    assert chk and chk[0]["vals"]["name"] == "1" and chk[0]["label"] == "got_it"
    assert "sold 3.0 kW to the grid" in c.outside_why(d, "en")
    # one tap: seen - the signs ignored for a week
    c.ov.save(chk[0]["fix"])
    run_minutes(c, monkeypatch, 1, start=1_000_000.0 + 3600)
    assert outside.active(c.ov.settings, "battery") is None
    assert not c._outside_listens("battery", 1_000_000.0 + 3 * 86400)
    assert c._outside_listens("battery", 1_000_000.0 + 8 * 86400)


def test_the_warning_ends_by_itself_48_hours_after_the_last_sign(monkeypatch):
    c = ctl()
    c.ov.settings["outside_control"] = {"battery": {"since": 0.0, "last": 1_000_000.0, "why": "settings"}}
    run_minutes(c, monkeypatch, 1, start=1_000_000.0 + 47 * 3600)
    assert outside.active(c.ov.settings, "battery") and c.blocked("battery") is None
    run_minutes(c, monkeypatch, 1, start=1_000_000.0 + 49 * 3600)
    assert outside.active(c.ov.settings, "battery") is None


def test_an_old_note_never_blocks():
    c = ctl()
    c.ov.settings["outside_control"] = {"battery": {"since": time.time(), "last": time.time(), "why": "settings"}}
    assert c.blocked("battery") is None
    assert c.outside_why(c.ov.settings["outside_control"]["battery"], "en") == "it did something other than Energy Pilot asked"


def test_changed_back_three_times_steps_aside(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    c = ctl()
    asyncio.run(c.tick())
    for _ in range(3):  # it held, then something else puts it back
        c.last["battery"]["t"] = time.time() - 120
        asyncio.run(c.tick())  # held: seen as written
        c.ha.states["select.mode"] = {"state": "Normal"}
        asyncio.run(c.tick())
    asyncio.run(c.outside_watch())
    d = outside.active(c.ov.settings, "battery") or {}
    assert d.get("why") == "settings"
    assert d.get("what") == [{"e": "select.mode", "set": "Hold", "now": "Normal"}]  # shown in the report (#243)


def test_never_taken_isnt_another_system_243(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    c = ctl()
    asyncio.run(c.tick())
    for _ in range(5):  # the inverter never shows what was written (rounded, refused): not someone else
        c.ha.states["select.mode"] = {"state": "Normal"}
        c.last["battery"]["t"] = time.time() - 120
        asyncio.run(c.tick())
    asyncio.run(c.outside_watch())
    assert outside.active(c.ov.settings, "battery") is None


def test_not_listened_to_while_unsure_or_busy():
    c = ctl()
    now = time.time()
    assert c._outside_listens("battery", now)
    c.testing = {"battery"}
    assert not c._outside_listens("battery", now)  # the self-test drives it
    c.testing = set()
    c.ov.settings["control"] = {"battery": "shadow"}
    assert not c._outside_listens("battery", now)
    c.ov.settings["control"] = {"battery": "control"}
    c.blocked = lambda part: "supplier"  # Octopus Intelligent Flux runs it
    assert not c._outside_listens("battery", now)


def test_not_while_the_grid_direction_is_learned(monkeypatch):
    c = ctl()
    c.ov.settings.pop("grid_sign")
    c.ov.grid_pair = lambda: None
    c.ov.grid_sign_found = lambda: None
    c.last["battery"] = {"intent": "hold", "t": 0}
    c.ov.f = {"soc": 50, "battery": 3000.0, "grid": 3500.0, "sun": 0.0, "grid_measured": True}
    run_minutes(c, monkeypatch, 15)
    assert outside.active(c.ov.settings, "battery") is None


def test_a_restart_making_the_controls_unavailable_is_no_outside_change_145(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)
    c = ctl()
    c._resync_ready = lambda *a, **k: False
    asyncio.run(c.tick())
    for st in ("unavailable", "unknown", "unavailable", "unavailable"):  # Home Assistant restarting, the GX reconnecting
        c.ha.states["select.mode"] = {"state": st}
        c.last["battery"]["t"] = time.time() - 120
        asyncio.run(c.tick())
    asyncio.run(c.outside_watch())
    assert outside.active(c.ov.settings, "battery") is None


def test_a_message_says_why():
    from datetime import datetime, timezone

    from energy_pilot.alerts import Alerts

    c = ctl()
    c.ov.settings["outside_control"] = {"battery": {"since": 1.0, "last": time.time(), "why": "behaviour",
                                                    "act": {"kind": "charge", "kw": 2.3, "a": 1798160000, "b": 1798160600}}}
    c.ov.controller = c
    c.ov.settings["language"] = "en"
    a = Alerts(c.ov)
    got = [x for x in a.found(datetime.now(timezone.utc)) if x[1] == "outside"]
    assert got and "charged 2.3 kW from the grid" in got[0][2]["why"]
