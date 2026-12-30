"""#346: a Sofar whose grid meter doesn't see the car (the charger is wired before it). The meter showed 0.5 kW while
the car took 6.2 kW: the fuse guard gave the car 32 A on a 6 kVA contract, and the battery the plan meant to charge got
no room at all and stayed at 8 % all night. The plan also started from the floor (20 %), not the real 8 %."""

from datetime import datetime, timedelta

from energy_pilot import evgrid
from energy_pilot.carspeed import decide
from energy_pilot.engine import Battery, Hour, plan_battery

# The tester's minute at 22:27: house 500 W, grid meter 490 W, car 6.2 kW, no sun, the battery waiting
FLOW = {"plug": True, "pv": 0, "house": 500, "battery": 0, "grid": 490, "ev": 6186, "grid_measured": True}
S = {"charger_kw": 7.4, "charger_phases": 1, "import_limit_kw": 6, "ev_follow_sun": False, "car_on": True}


def test_the_meter_cant_have_the_car_in_it():
    assert evgrid.missing(490, 6186, 0, 0)
    assert not evgrid.missing(6676, 6186, 0, 0)  # a meter that sees it: the house's 490 W left
    assert not evgrid.missing(490, 6186, 6000, 0)  # the sun gives the car its power: nothing to tell
    assert not evgrid.missing(490, 1000, 0, 0)  # a small draw: not enough to tell


def test_a_house_sensor_with_the_car_in_it_doesnt_fool_it():
    # The meter sees the car, and so does the house's sensor (not found yet): the meter is still "in"
    votes: dict = {}
    evgrid.watch(votes, {**FLOW, "grid": 6686, "house": 6686}, 1000.0)
    assert not votes.get("out")


def test_learned_after_a_few_votes():
    votes: dict = {}
    t = 0.0
    evgrid.watch(votes, FLOW, t)  # the first look only starts the steady time (#437)
    for _ in range(3):
        t += evgrid.VOTE_S
        evgrid.watch(votes, FLOW, t)
    assert not evgrid.outside(votes)
    evgrid.watch(votes, FLOW, t + 1)  # too soon after the last vote
    assert votes["out"] == 3
    evgrid.watch(votes, FLOW, t + evgrid.VOTE_S)
    assert evgrid.outside(votes)
    # a meter that sees the car gets "in" votes, and stays "in"
    votes2: dict = {}
    evgrid.watch(votes2, {**FLOW, "grid": 6686}, 0.0)
    for i in range(5):
        evgrid.watch(votes2, {**FLOW, "grid": 6686}, (i + 1) * evgrid.VOTE_S)
    assert votes2.get("in") == 5 and not evgrid.outside(votes2)
    # once flow() adds the car itself, the votes go on from the meter's own value (#437)
    evgrid.watch(votes, {**FLOW, "grid": 6676, "grid_raw": 490, "ev_grid_added": True}, t + 10 * evgrid.VOTE_S)
    assert votes["out"] == 5 and evgrid.outside(votes)


def test_the_car_stays_under_the_fuse_when_the_meter_misses_it():
    d = decide(FLOW, S, True, False, 20, False)
    # 6 kW less the house's 500 W: 23 A on one phase, not 32 A
    assert d["charge"] and d["current"] == 23 and d["why"] == "planned+fuse"


def test_a_meter_that_sees_the_car_is_as_before():
    d = decide({**FLOW, "grid": 6686}, S, True, False, 20, False)
    assert d["current"] == 23
    d = decide({**FLOW, "grid": 3686, "pv": 3000}, S, True, False, 20, False)  # the sun gives 3 kW of it: more room
    assert d["current"] == 32


def test_the_main_meter_sees_it_all():
    d = decide({**FLOW, "grid": 6686, "mains": 7000}, S, True, False, 20, False)
    assert d["current"] == 22  # the Linky's 7 kW less the car's 6.2 kW: 814 W for the rest, not the meter's 500 W


def test_the_battery_keeps_what_the_plan_gave_it():
    d = decide(FLOW, {**S, "batt_keep_w": 1150}, True, False, 20, False)
    assert d["current"] == 18  # (6000 - 500 - 1150) / 230
    # "car first", and a car that can only be on or off, still go first
    d = decide(FLOW, {**S, "batt_keep_w": 1150, "style": "car_first"}, True, False, 20, False)
    assert d["current"] == 23
    d = decide(FLOW, {**S, "batt_keep_w": 1150, "onoff": True}, True, False, 20, False)
    assert d["charge"] is False or d["current"] == 32


def test_the_plan_starts_from_the_real_level_under_the_floor():
    t0 = datetime(2026, 12, 24, 22, 0)
    hours = [Hour(t0 + timedelta(hours=i), 0.136 if i < 8 else 0.165, 0.0, 0.3, 0.0) for i in range(20)]
    b = Battery(capacity_kwh=8.9, max_charge_kw=5, min_soc=20, targets=[(6, 0, 30)])
    p = plan_battery(hours, 8, b)
    assert p.steps[0].soc_start == 8
    bought = sum(s.grid_kwh for s in p.steps[:8])
    assert bought > 0.3 * 8 + (30 - 8) / 100 * 8.9  # the house and the battery's whole way up from 8 %
    assert all(s.soc_end >= s.soc_start or s.soc_start >= 20 for s in p.steps)  # never down below the floor
    assert all(s.soc_end >= 20 - 1e-9 for s in p.steps if s.soc_start >= 20)
    # from the floor it is as before
    assert plan_battery(hours, 20, b).steps[0].soc_start == 20


def test_flow_adds_the_car_once_learned_and_finds_a_linky(tmp_path):
    import json
    from types import SimpleNamespace

    from energy_pilot.overview import Overview

    w = lambda v, u="W", name="": {"state": str(v), "attributes": {"unit_of_measurement": u, "device_class": "power", "friendly_name": name}}  # noqa: E731

    class HA:
        states = {"sensor.pv": w(0), "sensor.grid": w(490), "sensor.batt": w(0), "sensor.house": w(500), "sensor.ev": w(6186),
                  "sensor.linky_sinsts": w(7100, "VA", "Linky Puissance apparente")}
        config = {"time_zone": "UTC"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": {
        "pv_power": "sensor.pv", "grid_power": "sensor.grid", "battery_power": "sensor.batt", "house_power": "sensor.house",
        "ev_power": "sensor.ev"}, "ev_in_house": False}))
    ov = Overview(HA(), tmp_path)
    f = ov.flow()
    assert f["grid"] == 490 and not f["ev_grid_added"] and f["mains"] == 7100
    class Engine:
        learning = SimpleNamespace(state={"ev_grid": {"out": 4}})

        def ev_in_house(self):
            return False

        def __getattr__(self, name):
            return lambda *a, **k: None

    ov.engine = Engine()
    f = ov.flow()
    assert f["grid"] == 6676 and f["ev_grid_added"] and f["house"] == 500
