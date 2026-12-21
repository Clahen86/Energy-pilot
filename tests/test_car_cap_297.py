"""#297: a car without a level sensor never waits for more than its battery holds."""

from energy_pilot import chargers


def test_at_most_is_capped_by_the_battery():
    assert chargers.at_most({"need_kwh": 100, "car_kwh": 60}) == 60
    assert chargers.at_most({"need_kwh": 30, "car_kwh": 60}) == 30
    assert chargers.at_most({"need_kwh": 100}) == 100  # size unknown: the user's number
    assert chargers.at_most({"car_kwh": 60}) == 20  # nothing set: the usual 20 kWh
    assert chargers.at_most({"need_kwh": 100, "car_kwh": "x"}) == 100
    assert chargers.size_kwh({"car_kwh": 60}) == 60 and chargers.size_kwh({}) is None


def test_extra_car_need_uses_the_cap():
    c = {"need_kwh": 100, "car_kwh": 60}
    assert chargers.need(c, {"session_kwh": 10}) == 50


def test_a_charger_learns_what_it_really_gives():
    """#274: a Leaf at 3.7 kW behind a charger with no power set was planned at 7.4 kW."""
    from energy_pilot.evsoc import PowerSeen, charger_kw

    state: dict = {}
    p = PowerSeen(state, "sensor.leaf_power")
    for _ in range(30):
        p.see(True, 3650)
    p.see(True, 0)  # paused: the same session
    assert p.kw() is None
    p.see(False, 0)  # unplugged: the session counts
    assert p.kw() == 3.6
    assert charger_kw({"charger_kw": None}, p.kw()) == 3.6
    assert charger_kw({"charger_kw": 11}, p.kw()) == 3.6  # never more than seen
    assert PowerSeen(state, "sensor.leaf_power").kw() == 3.6  # kept in the learning state
    short = PowerSeen(state, "sensor.other")
    for _ in range(5):
        short.see(True, 7000)
    short.see(False, 0)
    assert short.kw() is None  # under 10 minutes: not a session to go by



def test_shadow_comparison_is_made_again_when_the_power_changes(monkeypatch):
    """#274: the comparison made at plug-in kept 7.4 kW after the owner set the charger to 3.7 kW."""
    from datetime import datetime, timedelta
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from energy_pilot.engine import Engine, Hour
    from energy_pilot.ghost import Ghosts

    now = datetime(2026, 12, 21, 23, tzinfo=ZoneInfo("Europe/Copenhagen"))
    hours = [Hour(now + timedelta(hours=i), 1.0 + 0.01 * i, 0.0, 0.5, 0.0) for i in range(8)]
    c2 = {"power": "x", "charger_kw": None, "need_kwh": 6}
    monkeypatch.setattr(chargers, "live", lambda st: [c2])
    monkeypatch.setattr(chargers, "ready_at", lambda c, n: None)
    e = Engine.__new__(Engine)
    e.ov = SimpleNamespace(settings={"charger_kw": 11, "chargers": [c2]}, controller=None)
    e.quiet_hours = lambda part: set()
    e.ghosts = Ghosts({})
    e.ghosts.part("car2").update(plug=True)
    e._ghost_plans(hours, now, {"cars": [{"plug": True}]}, 60)
    assert e.ghosts.part("car2")["plan"]["kw"] == 7.4 and len(e.ghosts.part("car2")["plan"]["hours"]) == 1
    e._ghost_plans(hours, now, {"cars": [{"plug": True}]}, 60)
    assert e.ghosts.part("car2")["plan"]["kw"] == 7.4  # unchanged: kept as made at plug-in
    c2["charger_kw"] = 3.7  # set while the car is in
    e._ghost_plans(hours, now, {"cars": [{"plug": True}]}, 60)
    plan = e.ghosts.part("car2")["plan"]
    assert plan["kw"] == 3.7 and len(plan["hours"]) == 2
