"""#241: battery and car charging from the grid together went over the fuse - the car (a Zappi, on or off) was stopped,
the battery took the room, and the car never got going again. In the car's planned hours the battery gives way."""
import time
from types import SimpleNamespace

from energy_pilot import control
from energy_pilot.carspeed import decide

S = {"charger_kw": 11, "charger_phases": 3, "import_limit_kw": 16, "ev_follow_sun": False, "onoff": True}


def test_onoff_car_not_stopped_by_the_battery_charging():
    flow = {"plug": True, "pv": 0, "house": 1500, "battery": 9900, "grid": 11400, "ev": 0}
    d = decide(flow, S, True, False, 20, False)
    assert d["charge"] and d["why"] == "planned"


def test_house_alone_over_the_fuse_still_stops_the_car():
    flow = {"plug": True, "pv": 0, "house": 9000, "battery": 0, "grid": 9000, "ev": 0}
    d = decide(flow, S, True, False, 20, False)
    assert not d["charge"] and d["why"] == "fuse"


def _ctl(car_t, ev_w=0):
    from datetime import datetime, timedelta, timezone

    from energy_pilot.engine import Battery

    t0 = (datetime.now(timezone.utc) - timedelta(minutes=58)).isoformat()
    c = control.Controller.__new__(control.Controller)
    bat = Battery(capacity_kwh=30, max_charge_kw=10, max_discharge_kw=10, min_soc=10, import_limit_kw=16)
    c.engine = SimpleNamespace(result={"battery": {"steps": [{"t": t0, "action": "charge_grid", "soc": 95, "grid": 10.0}],
                                                   "slot_min": 60, "target": 95}}, settings=lambda: bat, ev_in_house=lambda: False)
    c.ov = SimpleNamespace(flow=lambda: {"soc": 40, "house": 1000, "pv": 0, "ev": ev_w}, sell_sun=lambda: False, ev=lambda: None,
                           settings={"inverter_profile": "victron", "charger_kw": 11})
    c.ha = SimpleNamespace(config={"time_zone": "UTC"})
    c.car_why = ""
    c.bat_parts = lambda: []
    c.last = {"car": {"intent": "charge", "t": car_t}}
    c.mode = lambda p: "control"
    return c


def test_battery_keeps_room_for_a_car_just_started():
    it = _ctl(time.time()).intents()["battery"]
    assert it["intent"] == "charge" and it["ctx"]["power_w"] == 3800  # 16 - 1 house - 11 car - margin


def test_car_that_never_starts_doesnt_keep_the_battery_waiting():
    it = _ctl(time.time() - 600).intents()["battery"]
    assert it["ctx"]["power_w"] == 10000


def test_charger_meter_lagging_at_0_isnt_the_house():
    # That night: the grid still had the car in it (7.5 kW), the Zappi's meter already said 0 - stopped for the fuse
    flow = {"plug": True, "pv": 0, "house": 1800, "battery": 0, "grid": 9300, "ev": 0}
    s = {**S, "phase_room_a": 25 - 9300 / 690, "car_on": True}
    assert decide(flow, s, True, False, 20, False)["charge"]
    assert decide(flow, {**s, "car_on": False}, True, False, 20, False)["why"] == "fuse"  # not told to charge: as before


def test_fuse_guard_off_also_turns_off_the_per_phase_fuse():
    # #406: the owner turned the fuse guard off, yet the Zappi was stopped for "fuse" (per phase) again and again all night
    flow = {"plug": True, "pv": 0, "house": 1200, "battery": 3600, "grid": 15000, "ev": 0}
    s = {**S, "phase_room_a": 2.0, "car_on": False}
    assert decide(flow, s, True, False, 20, False)["why"] == "fuse"
    assert decide(flow, {**s, "ev_fuse_guard": False}, True, False, 20, False)["charge"]
