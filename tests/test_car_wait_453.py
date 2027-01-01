"""#453: a thing that runs cheaply waits while the car charges - when set to ("while_car": "wait"), or by itself when the
busiest phase comes near the main fuse - and goes on when the car is done. Never past a water heater's safety limits."""
import asyncio
from datetime import datetime, timedelta

from energy_pilot.engine import Hour
from energy_pilot.things import CAR_DONE_S, HEATER_OFF_H, MIN_C, PHASE_FREE_S, Things

T0 = datetime(2026, 12, 31, 8, 0)
CAR = 10000.0  # the car on three phases


class FakeHA:
    def __init__(self, states):
        self.states, self.calls = states, []

    async def call_service(self, domain, service, data, response=False):
        self.calls.append((domain, service, dict(data)))
        if service in ("turn_on", "turn_off") and (e := data.get("entity_id")) in self.states:
            self.states[e]["state"] = "on" if service == "turn_on" else "off"


def _flat(n=36):
    return [Hour(T0 + timedelta(hours=i), 1.0, 0.05, 0.5, 0.0) for i in range(n)]


def _heater(**kw):
    return {"things": [{"id": "h", "kind": "heater", "switch": "switch.flamco", "power": "sensor.flamco_w", **kw}]}


def _run(th, ha, st, start, minutes, car_w=CAR, room_a=None, step=30):
    for i in range(int(minutes * 60 / step)):
        asyncio.run(th.tick(ha, st, start + timedelta(seconds=step * i), 1.0, 0.05, 100, car_w=car_w, room_a=room_a))
    return start + timedelta(minutes=minutes)


def _setup(st, temp=None):
    th = Things({})
    th.plan(st, _flat(), T0, {}, {}, None)
    states = {"switch.flamco": {"state": "on"}, "sensor.flamco_w": {"state": "2400"}}
    if temp is not None:
        states["sensor.tank"] = {"state": str(temp), "attributes": {"device_class": "temperature", "unit_of_measurement": "°C"}}
    return th, FakeHA(states)


def test_waits_while_the_car_charges_and_goes_on_when_it_is_done():
    st = _heater(while_car="wait")
    th, ha = _setup(st)
    t = _run(th, ha, st, T0, 2)
    assert ha.states["switch.flamco"]["state"] == "off"
    assert th.view(st, t)[0]["car_wait"] == "car"
    t = _run(th, ha, st, t, 60)  # an hour of charging: still waiting
    assert ha.states["switch.flamco"]["state"] == "off"
    t = _run(th, ha, st, t, 3, car_w=0)  # the car pauses a few minutes: not done yet
    assert ha.states["switch.flamco"]["state"] == "off"
    _run(th, ha, st, t, CAR_DONE_S / 60 + 3, car_w=0)  # done
    assert ha.states["switch.flamco"]["state"] == "on"
    assert th.view(st, t + timedelta(minutes=20))[0]["car_wait"] is None


def test_off_by_default_without_a_phase_meter_and_never_when_set_to_keep_going():
    for st in (_heater(), _heater(while_car="run")):
        th, ha = _setup(st)
        _run(th, ha, st, T0, 30)
        assert ha.states["switch.flamco"]["state"] == "on"
        assert not any(c[1] == "turn_off" for c in ha.calls)
    st = _heater(while_car="run")
    th, ha = _setup(st)
    _run(th, ha, st, T0, 30, room_a=-3.0)  # a phase over the fuse: kept going all the same (the owner said so)
    assert ha.states["switch.flamco"]["state"] == "on"


def test_the_water_at_its_lowest_heats_while_the_car_charges():
    st = _heater(while_car="wait", temp_sensor="sensor.tank")
    th, ha = _setup(st, temp=55)
    t = _run(th, ha, st, T0, 2)
    assert ha.states["switch.flamco"]["state"] == "off"
    ha.states["sensor.tank"]["state"] = str(MIN_C - 0.5)
    t = _run(th, ha, st, t, 3)
    assert ha.states["switch.flamco"]["state"] == "on"
    ha.states["sensor.tank"]["state"] = str(MIN_C + 2)  # warmer again: it heats on until the car is done (no flapping)
    t = _run(th, ha, st, t, 10)
    assert ha.states["switch.flamco"]["state"] == "on"


def test_never_off_longer_than_a_tank_may_be_without_its_temperature():
    st = _heater(while_car="wait")
    th, ha = _setup(st)
    t = _run(th, ha, st, T0, HEATER_OFF_H * 60 - 5, step=60)
    assert ha.states["switch.flamco"]["state"] == "off"
    _run(th, ha, st, t, 10, step=60)
    assert ha.states["switch.flamco"]["state"] == "on"  # the car still charges, but the water must not go cold


def test_switched_on_by_hand_while_it_waits_is_left_on():
    st = _heater(while_car="wait")
    th, ha = _setup(st)
    t = _run(th, ha, st, T0, 2)
    assert ha.states["switch.flamco"]["state"] == "off"
    ha.states["switch.flamco"]["state"] = "on"  # someone wants hot water now
    _run(th, ha, st, t, 30)
    assert ha.states["switch.flamco"]["state"] == "on"


def test_heats_to_be_hot_by_its_time():
    st = _heater(while_car="wait", ready="12:00", kw=2.4, kwh=6.0)  # 2.5 h of heating
    th, ha = _setup(st)
    t = _run(th, ha, st, T0, 2)
    assert ha.states["switch.flamco"]["state"] == "off"
    _run(th, ha, st, T0.replace(hour=9, minute=30), 5)  # 2.5 h before 12:00: it heats
    assert ha.states["switch.flamco"]["state"] == "on"


def test_by_itself_when_a_phase_nears_the_main_fuse():
    st = _heater()
    th, ha = _setup(st)
    t = _run(th, ha, st, T0, 5, room_a=8.0)  # room on the phase: nothing happens
    assert ha.states["switch.flamco"]["state"] == "on"
    t = _run(th, ha, st, t, 1, room_a=1.0)  # the busiest phase near the fuse while the car charges: waits first
    assert ha.states["switch.flamco"]["state"] == "off"
    assert th.view(st, t)[0]["car_wait"] == "phase"
    t = _run(th, ha, st, t, 30, room_a=4.0)  # the car took the room back: not enough for the heater's ~10 A
    assert ha.states["switch.flamco"]["state"] == "off"
    t = _run(th, ha, st, t, PHASE_FREE_S / 60 - 2, room_a=20.0)  # room - but not for long yet
    assert ha.states["switch.flamco"]["state"] == "off"
    t = _run(th, ha, st, t, 5, room_a=20.0)
    assert ha.states["switch.flamco"]["state"] == "on"  # room for it for 10 minutes: on again
    # Tight again, then the car is done: on again at once after it
    t = _run(th, ha, st, t, 3, room_a=0.5)
    assert ha.states["switch.flamco"]["state"] == "off"
    _run(th, ha, st, t, CAR_DONE_S / 60 + 3, car_w=0, room_a=0.5)
    assert ha.states["switch.flamco"]["state"] == "on"


def test_a_tight_phase_without_the_car_is_left_to_the_fuse_guard():
    st = _heater()
    th, ha = _setup(st)
    _run(th, ha, st, T0, 10, car_w=0, room_a=-2.0)
    assert ha.states["switch.flamco"]["state"] == "on"


def test_in_shadow_nothing_is_switched():
    st = _heater(while_car="wait")
    th, ha = _setup(st)
    for i in range(10):
        asyncio.run(th.tick(ha, st, T0 + timedelta(seconds=30 * i), 1.0, 0.05, 100, act=False, car_w=CAR))
    assert ha.states["switch.flamco"]["state"] == "on" and not ha.calls


# ---------- a machine: its start waits ----------

MST = {"things": [{"id": "d", "kind": "machine", "start": "button.d_start", "power": "sensor.d", "mode": "cheap", "kwh": 1.0, "kw": 1.0,
                   "while_car": "wait"}]}


def _machine(st=MST):
    th = Things({})
    th.arm("d", True)
    th.plan(st, _flat(), T0, {}, {}, None)
    return th, FakeHA({"button.d_start": {"state": "unknown"}, "sensor.d": {"state": "0"}})


def test_a_machines_start_waits_for_the_car():
    th, ha = _machine()
    t = _run(th, ha, MST, T0, 5)
    assert not any(c[1] == "press" for c in ha.calls)
    assert th.view(MST, t)[0]["car_wait"] == "car"
    _run(th, ha, MST, t, CAR_DONE_S / 60 + 2, car_w=0)
    assert ("button", "press", {"entity_id": "button.d_start"}) in ha.calls


def test_a_machine_starts_anyway_to_be_done_by_its_time_or_when_started_now():
    st = {"things": [{**MST["things"][0], "ready": "09:10"}]}  # a 60-minute run, to be done by 09:10
    th, ha = _machine(st)
    t = _run(th, ha, st, T0, 2)
    assert not ha.calls  # time enough: it waits
    _run(th, ha, st, t, 5)
    assert ("button", "press", {"entity_id": "button.d_start"}) in ha.calls  # the last moment to be done by 09:10
    th, ha = _machine()
    th.start_now("d")
    _run(th, ha, MST, T0, 1)
    assert ("button", "press", {"entity_id": "button.d_start"}) in ha.calls


def test_a_running_machine_is_never_stopped_for_the_car():
    th, ha = _machine()
    ha.states["sensor.d"]["state"] = "1500"  # started by hand on the machine
    th.st("d")["running"] = True
    _run(th, ha, MST, T0, 10)
    assert not any(c[1] in ("turn_off",) for c in ha.calls)


# ---------- a small battery ----------

def test_a_small_battery_waits_and_charges_after_the_car():
    st = {"things": [{"id": "b", "kind": "battery", "switch": "switch.mower", "mode": "cheap", "kwh": 0.5, "kw": 0.1, "while_car": "wait"}]}
    th = Things({})
    th.plan(st, _flat(), T0, {}, {}, None)
    ha = FakeHA({"switch.mower": {"state": "off"}})
    t = _run(th, ha, st, T0, 5)
    assert ha.states["switch.mower"]["state"] == "off"
    _run(th, ha, st, t, CAR_DONE_S / 60 + 3, car_w=0)
    assert ha.states["switch.mower"]["state"] == "on"


def test_a_pool_pump_runs_when_its_hours_no_longer_fit_otherwise():
    st = {"things": [{"id": "p", "kind": "pump", "switch": "switch.pool", "hours_day": 6, "while_car": "wait"}]}
    late = T0.replace(hour=19)  # 5 h to midnight, 6 h to run: it must run now
    th = Things({})
    th.plan(st, [Hour(late + timedelta(hours=i), 1.0, 0.05, 0.5, 0.0) for i in range(12)], late, {}, {}, None)
    ha = FakeHA({"switch.pool": {"state": "off"}})
    _run(th, ha, st, late, 2)
    assert ha.states["switch.pool"]["state"] == "on"
