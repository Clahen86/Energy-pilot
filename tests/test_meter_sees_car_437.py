"""#437: a Victron VM-3P75CT grid meter that does see the car. Energy Pilot learned it didn't (the battery started
giving the car 10 kW, its sensor a little behind the meter), and from then on added the car to the grid: 12.5 kW on
the meter + 9.8 kW car = 22.3 kW shown, a false "23.4 kW over the 16 kW limit" note whose fix cleared the limit. Once
"out", no vote came again - the mistake was for good."""

import json
from types import SimpleNamespace

from energy_pilot import evgrid
from energy_pilot.overview import Overview

# 30 Dec just before 12:00, battery idle: meter 12.6 kW, car 9.8 kW, sun 0.57 kW, house sensor with the car taken off
SEES = {"plug": True, "pv": 566, "house": 3101, "battery": 0, "grid": 12633, "ev": 9799, "grid_measured": True}


def _run(votes, flow, n, t=0.0):
    for _ in range(n):
        t += evgrid.VOTE_S
        evgrid.watch(votes, flow, t)
    return t


def test_votes_go_on_after_the_car_is_added_and_take_a_wrong_out_back():
    votes = {"out": 30, "in": 0}  # learned wrong, from before the cap
    assert evgrid.outside(votes)
    added = {**SEES, "grid": 12633 + 9799, "grid_raw": 12633, "ev_grid_added": True}
    t = _run(votes, added, 3)
    assert votes["in"] == 2 and evgrid.outside(votes)  # the first look only starts the steady time; still "out"
    t = _run(votes, added, 5, t)
    assert not evgrid.outside(votes) and votes["side"] == "in"
    # and a meter that really misses the car (#346) gets "out" again after a while - not at the first odd minute
    miss = {"plug": True, "pv": 0, "house": 500, "battery": 0, "grid": 490, "ev": 6186, "grid_measured": True}
    t = _run(votes, miss, 2, t)
    assert not evgrid.outside(votes)
    _run(votes, miss, 12, t)
    assert evgrid.outside(votes)


def test_a_house_sensor_with_the_car_in_it_votes_in():
    # the car is in the house sensor (ev_in_house): flow() takes it off the house, and the meter less the car matches
    votes: dict = {}
    _run(votes, SEES, 4)
    assert votes.get("in") == 3 and not votes.get("out")


def test_a_battery_sensor_behind_the_meter_cant_vote_out():
    # the battery starts giving the car 11 kW: the meter drops at once, the battery's own sensor still says 0
    votes: dict = {}
    steady = {**SEES, "house": 12900, "grid": 12633}
    t = _run(votes, steady, 2)
    lag = {**steady, "grid": 1700}  # meter 1.7 kW, car 9.8 kW, battery "0" - looks as if the meter misses the car
    evgrid.watch(votes, lag, t + 30)
    evgrid.watch(votes, lag, t + 60)
    evgrid.watch(votes, {**lag, "battery": -10900}, t + 90)  # the sensor catches up
    evgrid.watch(votes, {**lag, "battery": -10900}, t + 300)
    assert not votes.get("out")


def _overview(tmp_path, settings, votes):
    w = lambda v: {"state": str(v), "attributes": {"unit_of_measurement": "W", "device_class": "power"}}  # noqa: E731

    class HA:
        states = {"sensor.pv": w(566), "sensor.grid": w(12633), "sensor.batt": w(0), "sensor.house": w(12900), "sensor.ev": w(9799)}
        config = {"time_zone": "UTC"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": {
        "pv_power": "sensor.pv", "grid_power": "sensor.grid", "battery_power": "sensor.batt", "house_power": "sensor.house",
        "ev_power": "sensor.ev"}, "ev_in_house": True, **settings}))
    ov = Overview(HA(), tmp_path)

    class Engine:
        learning = SimpleNamespace(state={"ev_grid": votes, "grid_peak": {"kw": 23.35, "at": "2026-12-30T11:00:00+00:00"}})

        def ev_in_house(self):
            return True

        def __getattr__(self, name):
            return lambda *a, **k: None

    ov.engine = Engine()
    return ov


def test_the_owners_yes_and_no_go_before_the_votes(tmp_path):
    ov = _overview(tmp_path, {}, {"out": 6})
    f = ov.flow()
    assert f["ev_grid_added"] and f["ev_grid_learned"] and f["grid"] == 12633 + 9799 and f["grid_raw"] == 12633
    ov = _overview(tmp_path, {"ev_in_grid": True}, {"out": 6})
    f = ov.flow()
    assert not f["ev_grid_added"] and f["grid"] == 12633 and f["grid_raw"] == 12633
    ov = _overview(tmp_path, {"ev_in_grid": False}, {"in": 9})
    f = ov.flow()
    assert f["ev_grid_added"] and not f["ev_grid_learned"] and f["grid"] == 12633 + 9799


def test_changing_the_choice_starts_the_learning_again(tmp_path):
    ov = _overview(tmp_path, {}, {"out": 6, "side": "out"})
    ov.save({"ev_in_grid": True}, "app")
    assert ov.settings["ev_in_grid"] is True
    assert ov.engine.learning.state["ev_grid"] == {} and "grid_peak" not in ov.engine.learning.state  # the 23 kW had the car twice
    ov.engine.learning.state["ev_grid"] = {"in": 3}
    ov.save({"ev_in_grid": True}, "app")  # the same again: nothing learned is lost
    assert ov.engine.learning.state["ev_grid"] == {"in": 3}
    ov.save({"ev_in_grid": None}, "app")
    assert ov.settings["ev_in_grid"] is None and ov.engine.learning.state["ev_grid"] == {}
