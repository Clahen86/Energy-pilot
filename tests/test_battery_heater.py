"""A battery outside in a cabinet (#198): its own and the cabinet's temperature, and a heater warmed before a charge."""

import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

from energy_pilot.engine import Engine, Hour
from energy_pilot.overview import Overview
from energy_pilot.things import Things

T0 = datetime(2026, 1, 10, 0, 0)
ST = {"things": [{"id": "bh", "kind": "battery_heater", "switch": "switch.cabinet_heater"}]}


def hours(prices):
    return [Hour(T0 + timedelta(hours=i), p, 0.05, 0.5, 0.0) for i, p in enumerate(prices)]


class FakeHA:
    def __init__(self, states):
        self.states, self.calls = states, []

    async def call_service(self, domain, service, data, response=False):
        self.calls.append((domain, service, dict(data)))
        if service in ("turn_on", "turn_off") and (e := data.get("entity_id")) in self.states:
            self.states[e]["state"] = "on" if service == "turn_on" else "off"


def planned(temp, charge_at=5, prices=None):
    th = Things({})
    th.batt_temp = {"battery": temp, "cabinet": None}
    hs = hours(prices or [1.0, 0.9, 0.5, 0.8, 0.7, 0.3, 0.3] + [1.0] * 17)
    charges = {hs[charge_at].start, hs[charge_at + 1].start}
    return th, hs, th.plan(ST, hs, T0, {}, {}, None, charges)[0]


# ---------- the temperature roles ----------

def _engine(states, roles, found="sensor.bms_temperature"):
    eng = Engine.__new__(Engine)
    eng.ha = SimpleNamespace(states=states)
    eng._temp_e = found
    eng.ov = SimpleNamespace(settings={"roles": roles}, role=lambda r: roles.get(r) or None)
    return eng


def test_chosen_battery_temperature_wins_over_the_found_one():
    t = {"attributes": {"device_class": "temperature", "unit_of_measurement": "°C"}}
    states = {"sensor.bms_temperature": {**t, "state": "18"}, "sensor.solinteg_cell": {**t, "state": "3.4"},
              "sensor.cabinet": {**t, "state": "-2"}}
    assert _engine(states, {}).battery_temp() == 18.0  # nothing chosen: found by itself
    eng = _engine(states, {"battery_temp": "sensor.solinteg_cell", "battery_cabinet_temp": "sensor.cabinet"})
    assert eng.battery_temp() == 3.4 and eng.cabinet_temp() == -2.0
    assert eng.battery_temps() == {"battery": 3.4, "cabinet": -2.0}
    assert _engine(states, {"battery_temp": ""}).battery_temp() is None  # switched off by the user


def test_a_fahrenheit_sensor_is_turned():
    states = {"sensor.f": {"state": "41", "attributes": {"unit_of_measurement": "°F"}}}
    assert round(_engine(states, {"battery_temp": "sensor.f"}).battery_temp(), 1) == 5.0


def test_cold_share_uses_the_chosen_role():
    t = {"attributes": {"device_class": "temperature"}}
    eng = _engine({"sensor.bms_temperature": {**t, "state": "20"}, "sensor.mine": {**t, "state": "1"}}, {"battery_temp": "sensor.mine"})
    from energy_pilot.blend import BatteryLearner

    bl = BatteryLearner({})
    for _ in range(20):
        bl.see_temp(5000, 50, 20.0, full=True)
        bl.see_temp(2500, 50, 1.0, full=True)
    assert bl.cold_share(eng.battery_temp()) == 0.5


def test_roles_listed_and_offered_as_temperature_sensors(tmp_path):
    t = {"device_class": "temperature", "unit_of_measurement": "°C"}
    states = {"sensor.cabinet": {"state": "4", "attributes": t}, "sensor.power": {"state": "4", "attributes": {"device_class": "power"}}}
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({}))
    o = Overview(SimpleNamespace(states=states, config={"time_zone": "UTC"}), tmp_path)
    assert o.role("battery_cabinet_temp") is None  # only when chosen
    c = o.candidates()
    assert [r["entity_id"] for r in c["battery_cabinet_temp"]] == ["sensor.cabinet"]
    o.save({"roles": {"battery_cabinet_temp": "sensor.cabinet", "battery_temp": "sensor.cabinet"}})
    assert o.role("battery_cabinet_temp") == "sensor.cabinet" and o.role("battery_temp") == "sensor.cabinet"


# ---------- the heater ----------

def test_heats_in_the_cheapest_slot_just_before_a_cold_charge():
    _, hs, p = planned(-3.0)
    assert p["charge_at"] == hs[5].start.isoformat()
    assert p["hours"] == [hs[4].start.isoformat()]  # 60 min, the cheaper of the two hours before the charge


def test_not_heated_when_warm_or_without_a_charge():
    assert planned(12.0)[2]["hours"] == []
    th = Things({})
    th.batt_temp = {"battery": -5.0}
    assert th.plan(ST, hours([1.0] * 24), T0, {}, {}, None, set())[0]["hours"] == []
    th.batt_temp = {"battery": None, "cabinet": None}
    assert th.plan(ST, hours([1.0] * 24), T0, {}, {}, None, {T0 + timedelta(hours=5)})[0]["hours"] == []


def test_the_cabinet_decides_without_the_batterys_own():
    th = Things({})
    th.batt_temp = {"battery": None, "cabinet": 1.0}
    hs = hours([1.0] * 24)
    assert th.plan(ST, hs, T0, {}, {}, None, {hs[6].start})[0]["hours"] == [hs[5].start.isoformat()]


def test_switched_on_before_the_charge_and_off_once_it_runs():
    th, hs, _ = planned(-3.0)
    ha = FakeHA({"switch.cabinet_heater": {"state": "off"}})
    asyncio.run(th.tick(ha, ST, hs[4].start + timedelta(minutes=1), 0.7, 0.05, 100))
    assert ha.states["switch.cabinet_heater"]["state"] == "on" and th.st("bh")["bh_by_us"]
    view = th.view(ST, hs[4].start + timedelta(minutes=2))[0]
    assert view["status"] == "heating" and view["temp"] == -3.0
    th.batt_temp = {"battery": 4.0}  # warmed 7 °C in the hour
    asyncio.run(th.tick(ha, ST, hs[5].start + timedelta(minutes=1), 0.3, 0.05, 100))  # the charge has begun
    assert ha.states["switch.cabinet_heater"]["state"] == "off" and not th.st("bh")["bh_by_us"]
    assert th.st("bh")["heat_rate"] > 6  # how fast it warms, learned


def test_off_once_warm_enough():
    th, hs, _ = planned(-3.0)
    ha = FakeHA({"switch.cabinet_heater": {"state": "off"}})
    asyncio.run(th.tick(ha, ST, hs[4].start + timedelta(minutes=1), 0.7, 0.05, 100))
    th.batt_temp = {"battery": 7.0}  # above the limit, still under limit + 5: kept on
    asyncio.run(th.tick(ha, ST, hs[4].start + timedelta(minutes=10), 0.7, 0.05, 100))
    assert ha.states["switch.cabinet_heater"]["state"] == "on"
    th.batt_temp = {"battery": 10.5}
    asyncio.run(th.tick(ha, ST, hs[4].start + timedelta(minutes=20), 0.7, 0.05, 100))
    assert ha.states["switch.cabinet_heater"]["state"] == "off"


def test_never_switches_off_a_heater_the_owner_turned_on():
    th, hs, _ = planned(-3.0)
    ha = FakeHA({"switch.cabinet_heater": {"state": "on"}})  # the owner's own frost guard
    for m in (1, 30, 61, 90):
        th.batt_temp = {"battery": 12.0 if m > 60 else -3.0}
        asyncio.run(th.tick(ha, ST, hs[4].start + timedelta(minutes=m), 0.7, 0.05, 100))
    assert not any(c[1] == "turn_off" for c in ha.calls) and ha.states["switch.cabinet_heater"]["state"] == "on"
    assert th.view(ST, hs[5].start)[0]["status"] == "owner"


def test_shadow_only_shows_what_it_would_do():
    th, hs, _ = planned(-3.0)
    ha = FakeHA({"switch.cabinet_heater": {"state": "off"}})
    asyncio.run(th.tick(ha, ST, T0 + timedelta(minutes=5), 0.7, 0.05, 100, act=False))
    assert th.view(ST, T0 + timedelta(minutes=5))[0]["status"] == "would"
    asyncio.run(th.tick(ha, ST, hs[4].start + timedelta(minutes=1), 0.7, 0.05, 100, act=False))
    assert ha.calls == [] and th.view(ST, hs[4].start + timedelta(minutes=1))[0]["status"] == "would_now"


def test_a_heater_it_switched_on_is_switched_off_in_shadow_or_when_removed():
    th, hs, _ = planned(-3.0)
    ha = FakeHA({"switch.cabinet_heater": {"state": "off"}})
    asyncio.run(th.tick(ha, ST, hs[4].start + timedelta(minutes=1), 0.7, 0.05, 100))
    assert th.owns()
    asyncio.run(th.tick(ha, {"things": []}, hs[4].start + timedelta(minutes=5), 0.7, 0.05, 100))
    assert ha.states["switch.cabinet_heater"]["state"] == "off" and not th.owns()
