"""#138: Energy Pilot covers the house itself for a battery without its own meter (Marstek without CT/P1)."""
import asyncio
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from energy_pilot import adapters, follow


def test_target_follows_the_import_with_a_cushion_and_gentle_steps():
    assert follow.target(0, 100, 0, 2500) == 0  # under the start: stays still
    assert follow.target(0, 900, 0, 2500) == 300  # starts, at most 300 W up a write
    assert follow.target(300, 400, 300, 2500) == 600
    assert follow.target(600, -200, 600, 2500) == 300  # selling: down at once
    assert follow.target(2400, 900, 2400, 2500) == 2500  # never past what it can give
    assert follow.target(500, None, 500, 2500) == 0  # no grid meter: 0 W


def test_split_by_power_and_skips_an_empty_one():
    packs = [{"part": "battery", "max_w": 2500, "soc": 50, "min_soc": 10},
             {"part": "bat2", "max_w": 2500, "soc": 10, "min_soc": 10}]
    assert follow.split(1000, packs) == {"battery": 1000.0, "bat2": 0.0}
    packs[1]["soc"] = 60
    assert follow.split(1000, packs) == {"battery": 500.0, "bat2": 500.0}
    assert follow.split(4000, packs) == {"battery": 2000.0, "bat2": 2000.0}


def test_write_due():
    assert follow.write_due(300, 0, 1)  # to 0 at once
    assert not follow.write_due(300, 320, 30)  # under the dead band
    assert not follow.write_due(300, 600, 5)  # too soon
    assert follow.write_due(300, 600, 11)


def test_marstek_profile_has_the_follow_steps():
    p = adapters.PROFILES["marstek_venus"]
    ents = ["switch.mv_rs485_control_mode", "number.mv_set_discharge_power", "select.mv_force_mode", "switch.mv_manual_mode"]
    calls = adapters.resolve(p["follow_start"], ents, {})
    assert {"domain": "number", "service": "set_value", "data": {"entity_id": "number.mv_set_discharge_power", "value": 0}} in calls
    assert adapters.resolve([(p["follow_power"], "number", "{power_w}")], ents, {"power_w": 700}) == [
        {"domain": "number", "service": "set_value", "data": {"entity_id": "number.mv_set_discharge_power", "value": 700}}]


def _ctl(settings, grid=900, last_intent="normal", seen_s=2):
    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    now = datetime.now(timezone.utc).timestamp() - seen_s
    c.ha = SimpleNamespace(states={"sensor.p1": {"state": str(grid), "last_updated": datetime.fromtimestamp(now, timezone.utc).isoformat()},
                                   "number.mv_set_discharge_power": {"state": "0", "attributes": {"min": 0, "max": 2500}},
                                   "select.mv_force_mode": {"state": "None", "attributes": {"options": ["None", "Charge", "Discharge"]}},
                                   "switch.mv_rs485_control_mode": {"state": "off"}})
    c.ov = SimpleNamespace(settings=settings, role=lambda r: "sensor.p1" if r == "grid_power" else None,
                           flow=lambda: {"grid": grid, "grid_measured": True, "soc": 50, "battery": 0.0,
                                         "batteries": [{"soc": 50, "power": 0.0}]})
    c.profile_key = lambda part="battery": "marstek_venus"
    c._pool = lambda part="battery": ["number.mv_set_discharge_power", "select.mv_force_mode", "switch.mv_rs485_control_mode"]
    c.last = {"battery": {"intent": last_intent}}
    c.sent = []

    async def send(calls, force=False, part=None):
        c.sent.append(calls)
        return "ok"
    c._send = send
    c.engine = None
    return c


def test_follow_tick_writes_the_power_only_when_on_and_normal():
    on = {"follow_house": True, "control": {"battery": "control"}, "battery_discharge_kw": 2.5}
    c = _ctl(on)
    asyncio.run(c.follow_tick())
    assert c.sent and c.sent[0][0]["data"] == {"entity_id": "number.mv_set_discharge_power", "value": 300}
    c = _ctl({**on, "follow_house": False})
    asyncio.run(c.follow_tick())
    assert not c.sent  # off by default
    c = _ctl(on, last_intent="hold")
    asyncio.run(c.follow_tick())
    assert not c.sent  # the plan holds: its own steps


def test_a_quiet_grid_meter_sends_the_battery_to_zero():
    on = {"follow_house": True, "control": {"battery": "control"}, "battery_discharge_kw": 2.5}
    c = _ctl(on, seen_s=300)
    c._follow, c._follow_at = {"battery": 800.0}, {"battery": time.time()}
    asyncio.run(c.follow_tick())
    assert c.sent[0][0]["data"]["value"] == 0


def test_normal_becomes_the_follow_start_when_on():
    c = _ctl({"follow_house": True, "control": {"battery": "control"}})
    c.profile_steps = lambda part="battery": {k: adapters.PROFILES["marstek_venus"][k] for k in ("normal", "hold", "charge", "export")}
    c.regs_for = lambda part: None
    calls = c.calls("battery", {"intent": "normal", "ctx": {}})
    assert any(x["service"] == "select_option" for x in calls)  # the forced discharge
    assert any(x["service"] == "set_value" and x["data"]["value"] == 0 for x in calls)  # starting at 0 W
    c._follow = {"battery": 700.0}  # already following: the power it has is left alone
    assert not any(x["service"] == "set_value" for x in c.calls("battery", {"intent": "normal", "ctx": {}}))


def test_meterless_is_asked_only_for_a_follow_battery_standing_still():
    from energy_pilot.selftest import _meterless

    ctl = SimpleNamespace(profile_key=lambda part="battery": "marstek_venus", ov=SimpleNamespace(settings={}))
    assert _meterless(ctl, {"battery": -5, "grid": 540})
    assert not _meterless(ctl, {"battery": -800, "grid": 100})  # it covered the house: it has a meter
    ctl.ov.settings["follow_house"] = True
    assert not _meterless(ctl, {"battery": -5, "grid": 540})  # already on
    other = SimpleNamespace(profile_key=lambda part="battery": "growatt_server", ov=SimpleNamespace(settings={}))
    assert not _meterless(other, {"battery": 0, "grid": 900})  # a hybrid inverter has its own meter


def test_the_check_asks_with_the_choice_as_the_fix():
    from energy_pilot.web import _meterless_ask

    ov = SimpleNamespace(settings={}, controller=SimpleNamespace(profile_key=lambda part="battery": "marstek_venus"))
    out = _meterless_ask(ov, [{"key": "follow_discharge", "level": "warn"}])
    assert out[-1] == {"key": "meterless", "level": "info", "vals": {}, "fix": {"follow_house": True}, "goto": "battery"}
    assert _meterless_ask(ov, []) == []  # nothing stood still: nothing asked
    ov.settings["follow_house"] = True
    assert len(_meterless_ask(ov, [{"key": "follow_discharge"}])) == 1


def test_the_self_test_normal_step_follows_but_no_other_step():
    """#143: during the self-test's "normal" the battery under test follows the house (it stood at 0 W and failed)."""
    on = {"follow_house": True, "control": {"battery": "shadow"}, "battery_discharge_kw": 2.5}
    c = _ctl(on, last_intent="hold")
    c.ov.selftest = SimpleNamespace(status=lambda: {"running": True, "step": {"part": "battery", "step": "normal"}})
    asyncio.run(c.follow_tick())
    assert c.sent and c.sent[0][0]["data"]["value"] == 300
    c = _ctl(on)
    c.ov.selftest = SimpleNamespace(status=lambda: {"running": True, "step": {"part": "battery", "step": "hold"}})
    asyncio.run(c.follow_tick())
    assert not c.sent


def test_the_self_test_normal_sends_the_follow_start_in_shadow_too():
    """#396: in shadow the test's "normal" sent the battery's own normal (standby, RS485 off) - the power the follow
    wrote was ignored and the step failed. Now it sends the forced discharge the follow needs; outside the test, shadow
    stays the battery's own normal."""
    c = _ctl({"follow_house": True, "control": {"battery": "shadow"}})
    c.profile_steps = lambda part="battery": {k: adapters.PROFILES["marstek_venus"][k] for k in ("normal", "hold", "charge", "export")}
    c.regs_for = lambda part: None
    c.ov.selftest = SimpleNamespace(status=lambda: {"running": True, "step": {"part": "battery", "step": "normal"}})
    calls = c.calls("battery", {"intent": "normal", "ctx": {}})
    assert any(x["service"] == "select_option" and x["data"]["option"].lower() == "discharge" for x in calls)
    c.ov.selftest = SimpleNamespace(status=lambda: {"running": False})
    calls = c.calls("battery", {"intent": "normal", "ctx": {}})
    assert not any(x["service"] == "select_option" and x["data"]["option"].lower() == "discharge" for x in calls)
