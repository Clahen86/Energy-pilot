"""#119 (three Marstek Venus E and a Homevolt run by Tibber, watched only): the balance counts the watched battery, a
battery whose level can't be read is held (never left discharging), Energy Pilot writes the batteries again when Home
Assistant comes back, and one battery read a moment late doesn't take the whole plan's level away."""
import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import batteries, control as C, follow, setupcheck
from energy_pilot.autofix import AutoFix, judge
from energy_pilot.engine import Battery
from energy_pilot.overview import Overview


# ---------- 1. the balance with a watched battery ----------

def _evening(n=120, w=-983.0):
    """Patrick's evening: no sun, the house on the Homevolt (discharging 983 W) - ours idle, the grid near 0."""
    return [{"pv": 0.0, "grid": 45.0 + (i % 5), "batt": 2.0, "house": 1026.0 + (i % 5), "w": w, "c": {}} for i in range(n)]


def test_the_watched_battery_is_part_of_the_balance():
    res = judge(_evening(), {}, {"grid_power", "battery_power"})
    assert res["ok"] is True
    # without it the house's 1 kW came from nowhere: "the meters don't add up (100 % of the time)"
    rows = [{**s, "w": 0.0} for s in _evening()]
    assert judge(rows, {}, {"grid_power", "battery_power"})["ok"] is False


def test_no_meter_is_mended_for_the_watched_battery():
    rows = _evening()
    for s in rows:
        s["c"] = {"sensor.homevolt_like": s["house"] + s["w"]}  # a sensor that would "fix" the house without it
    res = judge(rows, {"house_power": ["sensor.homevolt_like"]}, {"grid_power", "battery_power"})
    assert res["ok"] is True and "fix" not in res


class _Ov:
    def __init__(self, flow):
        self._f = flow
        self.settings = {}
        self.ha = SimpleNamespace(states={}, config={"country": "NL"})

    def flow(self):
        return self._f

    def candidates(self):
        return {}

    def grid_pair(self):
        return None

    def battery_pair(self):
        return None

    def _battery_unmeasured(self):
        return False


def test_autofix_puts_the_watched_power_beside_the_meters():
    a = AutoFix(_Ov({"pv": 0.0, "grid": 45.0, "house": 1026.0, "battery": 2.0, "ev": 0.0,
                     "batteries": [{"power": 2.0}], "watched": [{"power": -983.0, "soc": 60}]}))
    a.balance({}, {}, time.time())
    assert a.bal[-1]["w"] == -983.0


def test_autofix_doesnt_judge_without_the_watched_power():
    a = AutoFix(_Ov({"pv": 0.0, "grid": 45.0, "house": 1026.0, "battery": 2.0, "ev": 0.0,
                     "watched": [{"power": None, "soc": 60}]}))
    a.balance({}, {}, time.time())
    assert not a.bal


def test_setupcheck_adds_up_with_a_watched_battery():
    now = datetime(2026, 12, 12, 19, 10, tzinfo=timezone.utc)
    st = lambda v: {"state": str(v), "last_changed": now.isoformat()}  # noqa: E731
    roles = {"grid_power": "sensor.g", "house_power": "sensor.h"}
    ov = SimpleNamespace(ha=SimpleNamespace(states={"sensor.g": st(45), "sensor.h": st(1026)}), roles=lambda: roles,
                         flow=lambda: {"grid": 45, "house": 1026, "battery": 2, "pv": 0, "soc": 50,
                                       "watched": [{"power": -983.0, "soc": 60}]},
                         price_info={}, engine=SimpleNamespace(now_slot={"price": 1}), sun_source=None)
    got = {c["key"]: c for c in setupcheck.run(ov, now)}  # (a list of watched batteries made it fail before)
    assert got["balance"]["ok"] is True


def test_a_meter_that_reports_the_same_value_is_fresh():
    now = datetime(2026, 12, 12, 9, 41, tzinfo=timezone.utc)
    s = {"state": "300", "last_changed": (now - timedelta(hours=8)).isoformat(),
         "last_updated": (now - timedelta(hours=8)).isoformat(), "last_reported": (now - timedelta(minutes=1)).isoformat()}
    assert setupcheck._age(s, now) == 60


# ---------- 2. a battery whose level is unknown is held; everything written again after a reconnect ----------

def _guard_ctl(packs, prof="marstek_venus"):
    c = C.Controller.__new__(C.Controller)
    b = Battery(capacity_kwh=15, max_charge_kw=7, max_discharge_kw=7, min_soc=10, export=True)
    c.engine = SimpleNamespace(settings=lambda: b)
    c.ov = SimpleNamespace(flow=lambda: {"soc": 55, "battery": 0, "batteries": packs}, phase_room_a=lambda: None)
    c.ha = SimpleNamespace(config={"time_zone": "UTC"})
    c.profile_key = lambda part="battery": prof
    c._pool = lambda part="battery": []
    return c


def test_a_battery_whose_own_level_is_unknown_is_held():
    packs = [{"soc": 60}, {"soc": None}, {"soc": 50}]
    c = _guard_ctl(packs)
    for intent in ("export", "charge"):
        assert C.Controller._guard(c, "bat2", {"intent": intent, "ctx": {"power_w": 2000}})["intent"] == "hold"
        assert C.Controller._guard(c, "battery", {"intent": intent, "ctx": {"power_w": 2000}})["intent"] == intent
    assert C.Controller._guard(c, "bat2", {"intent": "normal", "ctx": {}})["intent"] == "normal"


def test_following_the_house_gives_nothing_to_a_battery_not_read():
    packs = [{"part": "battery", "max_w": 2500, "soc": 50, "min_soc": 10},
             {"part": "bat2", "max_w": 2500, "soc": None, "min_soc": 10}]
    assert follow.split(1000, packs) == {"battery": 1000.0, "bat2": 0.0}


class FakeHA:
    def __init__(self, states):
        self.states, self.sent, self.connects = states, [], 1

    async def call_service(self, domain, service, data):
        self.sent.append(data["entity_id"])


def _tick_ctl(ha):
    c = C.Controller.__new__(C.Controller)
    c.ha, c.last, c.log, c.drift = ha, {}, {}, {}
    call = {"domain": "select", "service": "select_option", "data": {"entity_id": "select.venus_force_mode", "option": "standby"}}
    c.intents = lambda **_k: {"battery": {"intent": "hold", "ctx": {"soc": 50}}}
    c.mode = lambda part: "control"
    c.calls = lambda part, w: [dict(call, data=dict(call["data"]))]
    c.blocked = lambda part: None
    c.profile_key = lambda part="battery": "marstek_venus"
    c.is_battery = lambda part: True
    c.bat_parts = lambda: []
    c.follow_on = lambda part: False
    c._restore = lambda part, intent: []
    c._pool = lambda part="battery": ["select.venus_force_mode"]
    c.ov = type("O", (), {"settings": {}, "flow": lambda self: {"soc": 50}})()
    return c


def _fast(monkeypatch):
    async def fast(_):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", fast)


def test_written_again_in_full_when_home_assistant_is_back(monkeypatch):
    _fast(monkeypatch)
    ha = FakeHA({"select.venus_force_mode": {"state": "standby", "attributes": {"options": ["standby", "charge", "discharge"]}}})
    c = _tick_ctl(ha)
    asyncio.run(c.tick())
    assert ha.sent == []  # already standby: nothing to write
    asyncio.run(c.tick())
    assert ha.sent == []
    ha.connects = 2  # Home Assistant restarted - the states look as before
    ha.states["select.venus_force_mode"] = {"state": "unavailable"}
    asyncio.run(c.resync())
    assert ha.sent == []  # its control isn't back yet: waited for
    ha.states["select.venus_force_mode"] = {"state": "standby", "attributes": {"options": ["standby", "charge", "discharge"]}}
    asyncio.run(c.resync())
    assert ha.sent == ["select.venus_force_mode"]  # written although it shows the value: forced, once
    asyncio.run(c.resync())
    asyncio.run(c.tick())
    assert ha.sent == ["select.venus_force_mode"]  # no more after that


def test_a_failed_write_is_tried_again_after_five_minutes(monkeypatch):
    _fast(monkeypatch)
    ha = FakeHA({"select.venus_force_mode": {"state": "discharge"}})

    async def down(domain, service, data):
        raise ConnectionError("not connected")
    ha.call_service = down
    c = _tick_ctl(ha)
    asyncio.run(c.tick())
    assert c.last["battery"]["result"].startswith("failed")
    sent = []

    async def up(domain, service, data):
        sent.append(data["entity_id"])
    ha.call_service = up
    asyncio.run(c.tick())
    assert sent == []  # not at once
    c.last["battery"]["t"] = time.time() - C.RETRY_FAILED_S - 1
    asyncio.run(c.tick())
    assert "select.venus_force_mode" in sent  # not left on discharge until the half-hour reassert


# ---------- 3. one battery read a moment late doesn't take the level away ----------

def test_a_battery_read_late_keeps_its_last_level_for_a_while():
    seen = {}
    packs = [{"soc": 60, "kwh": 5, "power": 0}, {"soc": 40, "kwh": 5, "power": 0}]
    held = batteries.hold_levels(seen, ["a", "b"], packs, 1000.0)
    assert batteries.combine(held[0], held[1:])[0] == 50
    gone = [{"soc": 60, "kwh": 5, "power": 0}, {"soc": None, "kwh": 5, "power": None}]
    held = batteries.hold_levels(seen, ["a", "b"], gone, 1300.0)
    assert batteries.combine(held[0], held[1:])[0] == 50
    assert gone[1]["soc"] is None  # the pack itself stays unknown (held by the guard)
    held = batteries.hold_levels(seen, ["a", "b"], gone, 1000.0 + batteries.SOC_GRACE_S + 1)
    assert batteries.combine(held[0], held[1:])[0] is None  # gone for longer: unknown, as before


def test_flow_keeps_the_level_while_one_battery_blinks(tmp_path):
    pct = lambda v: {"state": str(v), "attributes": {"unit_of_measurement": "%", "device_class": "battery"}}  # noqa: E731

    class HA:
        states = {"sensor.v1_soc": pct(60), "sensor.v2_soc": pct(40)}
        config = {"time_zone": "UTC"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({
        "roles": {"battery_soc": "sensor.v1_soc"}, "battery_kwh": 5,
        "batteries": [{"soc": "sensor.v2_soc", "kwh": 5}]}))
    ov = Overview(HA(), tmp_path)
    assert ov.flow()["soc"] == 50
    HA.states["sensor.v2_soc"] = {"state": "unavailable", "attributes": {}}
    f = ov.flow()
    assert f["soc"] == 50 and f["batteries"][1]["soc"] is None
