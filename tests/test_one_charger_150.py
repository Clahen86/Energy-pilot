"""#150: only one charger at a time - no overlapping planned hours, and charger 2 waits while charger 1 charges."""
from types import SimpleNamespace

from energy_pilot import control as ctl
from energy_pilot.control import Controller


def _c(st):
    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(config={"time_zone": "Europe/Copenhagen"})
    c.ov = SimpleNamespace(settings=st, role=lambda r: None)
    c._sun_on_more, c.more_why = {}, {}
    return c


ST = {"charger_kw": 11, "chargers": [{"power": "x", "charger_kw": 3.7, "now": True}]}
FIRST = {"intent": "charge", "ctx": {"current": 16, "phases": 3}}


def test_second_waits_while_first_draws():
    flow = {"pv": 0, "house": 12000, "battery": 0, "grid": 12000, "ev": 11000, "cars": [{"plug": True, "power": 0}]}
    c = _c({**ST, "chargers_one": True})
    assert c._more_intents(flow, {"cars": [{"hours": [], "need_kwh": 10}]}, FIRST)["car2"]["intent"] == "stop"
    c = _c(dict(ST))
    assert c._more_intents(flow, {"cars": [{"hours": [], "need_kwh": 10}]}, FIRST)["car2"]["intent"] == "charge"


def test_first_full_lets_second_go_after_wait(monkeypatch):
    flow = {"pv": 0, "house": 1000, "battery": 0, "grid": 1000, "ev": 0, "cars": [{"plug": True, "power": 0}]}
    c = _c({**ST, "chargers_one": True})
    t = [1000.0]
    monkeypatch.setattr(ctl.time, "time", lambda: t[0])
    res = {"cars": [{"hours": [], "need_kwh": 10}]}
    assert c._more_intents(flow, res, FIRST)["car2"]["intent"] == "stop"
    t[0] += Controller.ONE_WAIT_S + 1
    assert c._more_intents(flow, res, FIRST)["car2"]["intent"] == "charge"


def test_plan_has_no_overlap(monkeypatch):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from energy_pilot import chargers
    from energy_pilot.engine import Engine, Hour

    now = datetime(2026, 12, 9, 21, tzinfo=ZoneInfo("Europe/Copenhagen"))
    hours = [Hour(now + timedelta(hours=i), 1.0 + (0.5 if i < 3 else 0.0) + 0.01 * i, 0.0, 0.5, 0.0) for i in range(12)]
    c2 = {"power": "x", "charger_kw": 3.7}
    for one in (False, True):
        e = Engine.__new__(Engine)
        e.ov = SimpleNamespace(settings={"charger_kw": 11, "chargers": [c2], "chargers_one": one}, role=lambda r: None)
        e.quiet_hours = lambda part: set()
        monkeypatch.setattr(chargers, "live", lambda st: [c2])
        monkeypatch.setattr(chargers, "need", lambda c, n, *a, **k: 7.4)
        monkeypatch.setattr(chargers, "ready_at", lambda c, n: None)
        first = {"set": {hours[3].start, hours[4].start}}
        out = e._more_cars(hours, now, {"cars": [{"plug": True}]}, first, 60)
        got = {datetime.fromisoformat(t) for t in out[0]["hours"]}
        assert bool(got & first["set"]) is (not one)


def test_shadow_comparison_has_no_overlap(monkeypatch):
    """'Would charge - compared': charger 2's would-be charge keeps off the hours charger 1's already has."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from energy_pilot import chargers
    from energy_pilot.engine import Engine, Hour
    from energy_pilot.ghost import Ghosts

    now = datetime(2026, 12, 9, 21, tzinfo=ZoneInfo("Europe/Copenhagen"))
    hours = [Hour(now + timedelta(hours=i), 1.0 + (0.5 if i < 3 else 0.0) + 0.01 * i, 0.0, 0.5, 0.0) for i in range(12)]
    c2 = {"power": "x", "charger_kw": 3.7}
    monkeypatch.setattr(chargers, "live", lambda st: [c2])
    monkeypatch.setattr(chargers, "need", lambda c, n, *a, **k: 7.4)
    monkeypatch.setattr(chargers, "ready_at", lambda c, n: None)
    first = [hours[3].start, hours[4].start]
    for one in (False, True):
        e = Engine.__new__(Engine)
        e.ov = SimpleNamespace(settings={"charger_kw": 11, "chargers": [c2], "chargers_one": one}, controller=None)
        e.quiet_hours = lambda part: set()
        e.ghosts = Ghosts({})
        e.ghosts.part("car").update(plug=True)
        e.ghosts.set_plan("car", first, 22, {}, 11, 1)
        e.ghosts.part("car2").update(plug=True)
        e._ghost_plans(hours, now, {"cars": [{"plug": True}]}, 60)
        got = {datetime.fromisoformat(t) for t in e.ghosts.part("car2")["plan"]["hours"]}
        assert bool(got & set(first)) is (not one)


def test_the_faster_car_gets_the_cheapest_quarters(monkeypatch):
    """#274: the 3.7 kW Leaf plugged in first took the cheapest hours; the 11 kW car gets them, the Leaf around it."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from energy_pilot import chargers
    from energy_pilot.engine import Engine, Hour
    from energy_pilot.ghost import Ghosts

    now = datetime(2026, 12, 9, 21, tzinfo=ZoneInfo("Europe/Copenhagen"))
    hours = [Hour(now + timedelta(hours=i), 1.0 + (0.5 if i < 3 else 0.0) + 0.01 * i, 0.0, 0.5, 0.0) for i in range(12)]
    c2 = {"power": "x", "charger_kw": 3.7}
    monkeypatch.setattr(chargers, "live", lambda st: [c2])
    monkeypatch.setattr(chargers, "need", lambda c, n, *a, **k: 3.7)
    monkeypatch.setattr(chargers, "ready_at", lambda c, n: None)
    e = Engine.__new__(Engine)
    e.ov = SimpleNamespace(settings={"charger_kw": 11, "chargers": [c2], "chargers_one": True, "ev_need_kwh": 22}, controller=None,
                           ev=lambda: {})
    e.quiet_hours = lambda part: set()
    e.ghosts = Ghosts({})
    e.ghosts.part("car2").update(plug=True)
    e.ghosts.set_plan("car2", [hours[3].start], 3.7, {}, 3.7, 1)  # the Leaf, first: the cheapest hour
    e.ghosts.part("car").update(plug=True)
    monkeypatch.setattr("energy_pilot.engine.car_kw", lambda self: 11.0)
    e.habits = SimpleNamespace(need=lambda v: v)
    e._ghost_plans(hours, now, {"cars": [{"plug": True}]}, 60)
    car = {datetime.fromisoformat(t) for t in e.ghosts.part("car")["plan"]["hours"]}
    assert hours[3].start in car  # the fast car takes the cheapest hour
    leaf = {datetime.fromisoformat(t) for t in e.ghosts.part("car2")["plan"]["hours"]}
    assert not leaf & car  # the Leaf planned again in the same round, around it
