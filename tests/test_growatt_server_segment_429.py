"""#429: a Growatt MIN/MOD TL-XH through Home Assistant's own growatt_server (token login) only charges from the grid
inside a "Battery first" time segment and only sells from the battery inside a "Grid first" one - the limits alone did
nothing. Energy Pilot uses its own segment 9 (growatt_server.update_time_segment) and leaves the owner's 1-8 alone.
Without the action (older Home Assistant, a password login where it raises) the profile still steers by the limits."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot.control import Controller
from energy_pilot.selftest import SelfTest, error_kind

from test_huawei_device_225 import HA
from test_powerwall_teslemetry import OV

SEG = "growatt_server.update_time_segment"
# Entity ids as the integration names them in English (from its translation keys), on the MIN's own device
REG = [{"entity_id": f"{d}.mod6000_{k}", "platform": "growatt_server", "device_id": "min1", "translation_key": k}
       for d, k in (("number", "battery_charge_power_limit"), ("number", "battery_charge_soc_limit"),
                    ("number", "battery_discharge_power_limit"), ("number", "battery_discharge_soc_limit_on_grid"),
                    ("number", "battery_discharge_soc_limit_off_grid"), ("switch", "charge_from_grid"))] + [
    {"entity_id": "sensor.mod6000_state_of_charge", "platform": "growatt_server", "device_id": "min1"},
    {"entity_id": "sensor.mod6000_battery_power", "platform": "growatt_server", "device_id": "min1"}]
SERVICES = {"growatt_server": {"update_time_segment": {"fields": {}}, "read_time_segments": {"fields": {}}},
            "number": {"set_value": {}}, "switch": {"turn_on": {}, "turn_off": {}}}


class OV2(OV):
    def save(self, changes, source=None):
        self.settings.update(changes)


class GrowattHA(HA):
    def __init__(self, states, reg, services=SERVICES, refuse=None):
        super().__init__(states, reg)
        self.services, self.refuse, self.sent = services, refuse, []

    async def command(self, msg):
        if msg["type"] == "get_services":
            return self.services
        if msg["type"] == "config/device_registry/list":
            return [{"id": "min1", "name": "MOD6000TL3-XH", "model": "MIN"}]
        return await super().command(msg)

    async def call_service(self, domain, service, data):
        if self.refuse and f"{domain}.{service}" == SEG:
            raise RuntimeError(self.refuse)
        self.sent.append((f"{domain}.{service}", dict(data)))


def ctl(**kw):
    c = Controller(GrowattHA({e["entity_id"]: {"state": "1"} for e in REG}, REG, **kw),
                   OV2({"battery_soc": "sensor.mod6000_state_of_charge", "battery_power": "sensor.mod6000_battery_power"},
                       {"inverter_profile": "growatt_server"}), None)
    asyncio.run(c.discover())
    return c


def ctx(c):
    lease = adapters.alpha_windows(datetime(2026, 12, 30, 2, 10), None, datetime(2026, 12, 30, 4, 0))
    return {"min_soc": 10, "soc": 55, "target": 90, "rate": 80, "device_id": c.battery_device, **lease}


def segs(calls):
    return [x["data"] for x in calls if f"{x['domain']}.{x['service']}" == SEG]


def test_charge_and_sell_in_segment_9_on_the_inverters_device():
    c = ctl()
    assert c.battery_device == "min1"
    x = ctx(c)
    charge = c.calls("battery", {"intent": "charge", "ctx": x})
    assert segs(charge) == [{"device_id": "min1", "segment_id": 9, "batt_mode": "battery_first",
                             "start_time": x["lease_from"], "end_time": x["lease_to"], "enabled": True}]
    assert f"{charge[-1]['domain']}.{charge[-1]['service']}" == SEG, "the segment last: the limits are in place first"
    data = [y["data"] for y in charge]
    assert {"entity_id": "number.mod6000_battery_charge_soc_limit", "value": 90} in data
    assert {"entity_id": "number.mod6000_battery_charge_power_limit", "value": 80} in data
    assert any(y["service"] == "turn_on" and y["data"]["entity_id"] == "switch.mod6000_charge_from_grid" for y in charge)
    sell = c.calls("battery", {"intent": "export", "ctx": x})
    assert segs(sell) == [{"device_id": "min1", "segment_id": 9, "batt_mode": "grid_first",
                           "start_time": x["lease_from"], "end_time": x["lease_to"], "enabled": True}]
    data = [y["data"] for y in sell]
    assert {"entity_id": "number.mod6000_battery_discharge_soc_limit_on_grid", "value": 90} in data
    assert {"entity_id": "number.mod6000_battery_discharge_power_limit", "value": 80} in data
    assert not any("off_grid" in str(d.get("entity_id")) for d in data), "never the off-grid floor"
    assert x["lease_from"] < x["lease_to"], "inside the day"


def test_normal_and_hold_turn_segment_9_off():
    c = ctl()
    off = {"device_id": "min1", "segment_id": 9, "batt_mode": "load_first", "start_time": "00:00", "end_time": "00:01", "enabled": False}
    for intent in ("normal", "hold"):
        calls = c.calls("battery", {"intent": intent, "ctx": ctx(c)})
        assert segs(calls) == [off], intent
        assert all(d["segment_id"] == 9 for d in segs(calls)), "the owner's segments 1-8 are never written"
    hold = [y["data"] for y in c.calls("battery", {"intent": "hold", "ctx": ctx(c)})]
    assert {"entity_id": "number.mod6000_battery_discharge_power_limit", "value": 0} in hold


def test_hold_without_the_power_limit_turns_it_off_too():
    reg = [e for e in REG if not e["entity_id"].endswith("discharge_power_limit")]
    c = Controller(GrowattHA({e["entity_id"]: {"state": "1"} for e in reg}, reg),
                   OV2({"battery_soc": "sensor.mod6000_state_of_charge"}, {"inverter_profile": "growatt_server"}), None)
    asyncio.run(c.discover())
    assert [d["enabled"] for d in segs(c.calls("battery", {"intent": "hold", "ctx": ctx(c)}))] == [False]


def test_older_home_assistant_without_the_action_still_steers_by_the_limits():
    c = ctl(services={k: v for k, v in SERVICES.items() if k != "growatt_server"})
    assert not adapters.missing(c.check()), "not a missing control: the profile works as before"
    for intent in ("normal", "hold", "charge", "export"):
        calls = c.calls("battery", {"intent": intent, "ctx": ctx(c)})
        assert calls and not segs(calls), intent


def _nap(monkeypatch):
    async def nap(_s):
        return None
    monkeypatch.setattr("energy_pilot.control.asyncio.sleep", nap)


def test_a_password_login_leaves_the_action_out_and_the_rest_still_goes(monkeypatch):
    _nap(monkeypatch)
    c = ctl(refuse="This action requires token authentication (V1 API).")
    calls = c.calls("battery", {"intent": "charge", "ctx": ctx(c)})
    assert not asyncio.run(c._send(calls, force=True)).startswith("failed")  # (the fake never shows the values: not_confirmed)
    assert c.ov.settings["refused_steps"] == [SEG]
    assert "number.set_value" in [s for s, _d in c.ha.sent]
    assert not segs(c.calls("battery", {"intent": "normal", "ctx": ctx(c)})), "not sent again"
    # the self-test says why its charge did nothing: the action was refused, not "the battery didn't react"
    t = SelfTest.__new__(SelfTest)
    t.ctl, t.ov = c, c.ov
    why = t._left_out("charge")
    assert "token authentication" in why and error_kind(why) == f"{SEG}:auth"


def test_a_cloud_hiccup_is_not_a_refusal(monkeypatch):
    _nap(monkeypatch)
    c = ctl(refuse="Could not reach the Growatt server to change the setting. Try again later.")
    calls = c.calls("battery", {"intent": "charge", "ctx": ctx(c)})
    assert asyncio.run(c._send(calls, force=True)).startswith("failed")
    assert not c.ov.settings.get("refused_steps"), "tried again next time, never left out for good"
    assert segs(c.calls("battery", {"intent": "charge", "ctx": ctx(c)}))
    assert c._may_refuse({"domain": "growatt_server", "service": "update_time_segment", "data": {"device_id": ""}},
                         "Action growatt_server.update_time_segment not found") is None, "never without a device"


def test_selftest_names_a_missing_action():
    c = SimpleNamespace(profile_key=lambda part="battery": "growatt_server", services={"number.set_value"})
    t = SelfTest.__new__(SelfTest)
    t.ctl, t.ov = c, SimpleNamespace(settings={})
    assert error_kind(t._left_out("export")) == f"{SEG}:no_service"
    c.services = {SEG}
    assert t._left_out("export") is None
