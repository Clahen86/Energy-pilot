"""#248: a car slower than its charger - its own max charging power; the plan and the current never count on more."""

from types import SimpleNamespace

from energy_pilot import chargers
from energy_pilot.carspeed import car_draw, decide

S = {"charger_kw": 11, "charger_phases": 3}


def f(pv=0, house=500, plug=True):
    return {"pv": pv, "house": house, "battery": 0, "plug": plug, "grid": None, "ev": 0}


def test_none_given_changes_nothing():
    assert chargers.car_max_kw({}, "car") is None
    assert chargers.capped(11.0, {}, "car") == 11.0
    assert decide(f(), S, True, False, 20, False)["current"] == 16


def test_car_one_extra_and_listed_cars():
    assert chargers.car_max_kw({"ev_car_max_kw": 7.4}, "car") == 7.4
    assert chargers.car_max_kw({}, "car2", {"max_kw": "3,7".replace(",", ".")}) == 3.7
    st = {"cars": [{"id": "a", "max_kw": 5}, {"id": "b"}], "car_in": {"car": "a", "car2": "b"}, "ev_car_max_kw": 9}
    assert chargers.car_max_kw(st, "car") == 5  # the car in it wins over charger 1's own
    assert chargers.car_max_kw(st, "car2", {"max_kw": 3}) is None  # car b has none
    assert chargers.car_max_kw({"ev_car_max_kw": "x"}, "car") is None and chargers.car_max_kw({"ev_car_max_kw": 0}, "car") is None


def test_plan_counts_on_the_slower():
    from energy_pilot import engine

    eng = SimpleNamespace(ov=SimpleNamespace(settings={"charger_kw": 11, "ev_car_max_kw": 7.4}), car_size=None)
    assert engine.car_kw(eng) == 7.4
    eng2 = SimpleNamespace(ov=SimpleNamespace(settings={}))
    assert engine.extra_kw(eng2, {"charger_kw": 11, "max_kw": 3.7}, "car2") == 3.7


def test_current_never_over_the_car():
    d = decide(f(), {**S, "car_max_kw": 7.4}, True, False, 20, False)
    assert d["current"] == 11  # 7.4 kW on 3 phases = 10.7 -> 11 A (not 16)
    d = decide(f(pv=12000, house=500), {**S, "car_max_kw": 7.4}, False, False, 20, False)
    assert d["charge"] and d["current"] <= 11


def test_one_phase_car_on_three_phase_charger_left_to_itself():
    # 3.7 kW over 3 phases is 5 A, under the lowest step: the car limits itself, the charger isn't held at 6 A
    assert decide(f(), {**S, "car_max_kw": 3.7}, True, False, 20, False)["current"] == 16


def test_on_off_charger_untouched_and_draw_capped():
    assert decide(f(), {**S, "car_max_kw": 7.4, "onoff": True}, True, False, 20, False)["current"] == 16
    flow = {"ev": 0, "grid": 20000, "house": 1000, "pv": 0, "battery": 0}
    assert car_draw(flow, {**S, "car_on": True, "car_max_kw": 7.4}) == 7400


def test_saved_and_shown():
    import inspect
    from pathlib import Path

    from energy_pilot import overview, web

    assert '"ev_car_max_kw"' in inspect.getsource(overview) and "ev_car_max_kw" in web.RANGES
    page = (Path(overview.__file__).parent / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'data-carn="${i}:max_kw"' in page and 'data-chgn="${i}:max_kw"' in page and 'numIn("ev_car_max_kw"' in page
