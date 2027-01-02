"""The fixes of 1.73.0: the car counted twice (#465), a Zappi with "car first" (#468), its sensors found (#461), a car
asleep (#466), a Fronius covering only the house (#462), a charger that did as told (#463), the charging loss (#467)."""
from types import SimpleNamespace

import pytest

from energy_pilot import adapters, detect, evsoc, evsplit
from energy_pilot.control import Controller

FLOW = {"ev": 10770.0, "house": 11519.0, "house_raw": 11519.0, "grid": 11570.0, "grid_measured": True, "pv": 0.0, "battery": 0.0}


def test_car_in_the_house_sensor_is_seen_live():
    assert evsplit.has_car(FLOW) is True
    assert evsplit.has_car({**FLOW, "house_raw": 750.0}) is False  # the house alone
    assert evsplit.has_car({**FLOW, "house_raw": 6000.0}) is None  # adds up neither way
    assert evsplit.has_car({**FLOW, "ev": 0.0}) is None
    assert evsplit.has_car({**FLOW, "ev_grid_added": True}) is None
    # a meter that doesn't see the car and a house sensor without it: not taken for a car in the house
    assert evsplit.has_car({**FLOW, "ev": 6000.0, "house_raw": 500.0, "grid": 500.0}) is None


def test_live_votes_need_several_minutes():
    v = {}
    assert [evsplit.watch(v, FLOW, 1000.0 + 60 * i) for i in range(8)] == [False] * 6 + [True] * 2
    for i in range(20, 60):
        on = evsplit.watch(v, {**FLOW, "house_raw": 750.0}, 1000.0 + 120 * i)
    assert on is False


@pytest.mark.parametrize("raw,intent", [(11519.0, "charge"), (None, "hold")])
def test_import_limit_counts_the_car_once(raw, intent):
    from test_import_limit_live import _ctl
    c = _ctl(11519, limit=16.0)
    f = {**c.ov.flow(), **FLOW, "house_raw": raw, "soc": 30}
    c.ov.flow = lambda: f
    assert c.intents()["battery"]["intent"] == intent


def test_zappi_sensors():
    assert not detect.not_car_power("sensor.myenergi_zappi_1_power_ct_internal_load")
    for e in ("sensor.myenergi_home_power_export", "sensor.myenergi_home_power_import", "sensor.myenergi_eddi_1_power_ct_internal_load",
              "sensor.myenergi_zappi_1_power_ct_generation_battery", "sensor.myenergi_home_home_consumption"):
        assert detect.not_car_power(e), e
    assert not detect.not_car_power("sensor.easee_power")


def test_zappi_found_by_itself():
    import asyncio
    w = lambda n: {"state": "0", "attributes": {"device_class": "power", "unit_of_measurement": "W", "friendly_name": n}}  # noqa: E731
    st = {"sensor.myenergi_home_power_export": w("Power export"),
          "sensor.myenergi_zappi_1_power_ct_internal_load": w("Internal load"),
          "sensor.myenergi_zappi_1_plug_status": {"state": "EV Disconnected", "attributes": {"friendly_name": "Plug"}}}
    ents = [{"entity_id": e, "platform": "myenergi", "device_id": "z" if "zappi" in e else "h"} for e in st]
    dev = detect.charger_devices(ents, {"z": {"name": "Zappi"}, "h": {"name": "Hub"}}, st)
    assert len(dev) == 1 and dev[0]["roles"]["ev_power"].endswith("internal_load") and dev[0]["roles"]["ev_plug"].endswith("plug_status")

    async def command(msg):
        return {"config/entity_registry/list": ents, "config/device_registry/list": []}.get(msg["type"], {})
    ha = SimpleNamespace(states=st, command=command, config={})
    found = asyncio.run(detect.detect(ha))
    assert found["ev_power"]["entity_id"].endswith("internal_load") and found["ev_plug"]["entity_id"].endswith("plug_status")


def test_a_car_asleep_keeps_its_level():
    k, e, h = {}, "sensor.car", 3600.0
    see = lambda raw, kwh, plug, t: evsoc.last_known(k, e, raw, raw, kwh, 75.0, plug, t, 11.0)  # noqa: E731
    assert see(40.0, 21.7, False, 0.0) == 40.0  # parked; the last session still stands on the charger
    assert see(None, 21.7, False, h) is None
    assert see(None, 0.0, True, 5 * h) == 40.0
    assert see(None, 10.0, True, 6 * h) == pytest.approx(40 + 9.39 / 75 * 100, abs=0.1)
    assert see(None, 30.0, True, 30 * h) == pytest.approx(40 + 28.17 / 75 * 100, abs=0.1)  # still in: as long as it takes
    assert see(None, None, False, 31 * h) is None
    assert see(None, 0.0, True, 32 * h) is None  # it has been out since: not known


def test_loss_follows_the_power():
    assert evsoc.loss(None) == 0.9 and evsoc.loss(2.0) == 0.873 and evsoc.loss(22) == 0.939
    assert evsoc.loss(3.7) == pytest.approx(0.899, abs=0.001)
    assert evsoc.need_kwh(50, 80, 60, 2.3) > evsoc.need_kwh(50, 80, 60) > evsoc.need_kwh(50, 80, 60, 11)


def test_fronius_gives_only_the_house():
    steps = adapters.PROFILES["fronius"]
    ent = "number.byd_battery_discharge_power_limit"
    for key, want in (("normal", 100), ("normal_house", 2)):
        calls = adapters.resolve(steps[key], [ent], {"house_rate": adapters.ref_rate(0.8, 40960)})
        assert [c["data"]["value"] for c in calls if c["data"].get("entity_id") == ent] == [want], key


@pytest.mark.parametrize("w,parts,ok", [("40960", [], True), ("unknown", [], False), ("40960", ["bat2"], False)])
def test_fronius_house_cap_needs_the_reference(w, parts, ok):
    c = Controller.__new__(Controller)
    c.ov = SimpleNamespace(settings={})
    c.profile_key = lambda part="battery": "fronius"  # (the real profile_steps: what it leaves out is never sent)
    c.behind_emma = lambda: False
    c._pool = lambda part: []
    c.bat_parts = lambda: parts
    c._profile_state = lambda key, part="battery": {"state": w, "attributes": {"unit_of_measurement": "W"}}
    assert c.can_cap_house() is ok


@pytest.mark.parametrize("intent,w,ok", [("charge", 10800.0, True), ("charge", 0.0, False), ("stop", 0.0, True), ("stop", 7000.0, False),
                                         ("charge", None, False)])
def test_the_cars_power_confirms_an_action(intent, w, ok):
    c = Controller.__new__(Controller)
    c.ov = SimpleNamespace(flow=lambda: {"ev": w, "ev_main": w})
    assert c._car_obeys("car", {"result": "ok", "intent": intent, "confirm": {"confirmed": 0, "unseen": 1}}) is ok
    assert c._car_obeys("car", {"result": "failed", "intent": intent, "confirm": {"unseen": 1}}) is False


def test_fronius_covers_the_house_while_a_car_charges(monkeypatch):
    """From the plan to the order sent: 700 W house, a car on a charger Energy Pilot doesn't run."""
    from test_import_limit_live import _ctl
    c = _ctl(700, limit=None)
    f = {**c.ov.flow(), "house": 700.0, "house_raw": 700.0, "ev": 11000.0, "soc": 60, "plug": True}
    c.ov.flow = lambda: f
    c.ov.settings = {**c.ov.settings, "inverter_profile": "fronius", "car_not_battery": True}
    c.engine.result["battery"]["steps"][0]["action"] = "normal"
    c._foreign_car = lambda f: True
    c._profile_state = lambda key, part="battery": {"state": "40960", "attributes": {"unit_of_measurement": "W"}}
    want = c.intents()["battery"]
    assert want["intent"] == "normal" and want["ctx"]["house_rate"] == 2
    dis = "number.byd_battery_discharge_power_limit"
    monkeypatch.setattr(c, "_pool", lambda part: [dis], raising=False)
    monkeypatch.setattr(c, "follow_wanted", lambda part: False, raising=False)
    monkeypatch.setattr(c, "regs_for", lambda part: {}, raising=False)
    monkeypatch.setattr(c, "_clamp", lambda calls: calls, raising=False)
    val = lambda w: [x["data"]["value"] for x in c.calls("battery", w) if x["data"].get("entity_id") == dis]  # noqa: E731
    assert val(want) == [2]
    c._foreign_car = lambda f: False
    assert val(c.intents()["battery"]) == [100]  # the car is done: full power again
