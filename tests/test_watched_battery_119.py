"""#119: a battery another system steers (Homevolt by Tibber) - watched only: never planned nor controlled, part of the
house's balance, and ours don't fill up from it."""
from energy_pilot import batteries
from test_foreign_car_hold import _ctl

S = {"batteries": [{"soc": "sensor.m_soc", "power": "sensor.m_w"}, {"soc": "sensor.hv_soc", "power": "sensor.hv_w", "watch": True}]}


def test_watched_is_not_an_extra():
    assert [b["soc"] for b in batteries.extras(S)] == ["sensor.m_soc"]
    assert [b["soc"] for b in batteries.watched(S)] == ["sensor.hv_soc"]


def _with_watched(w, grid):
    c = _ctl(0)
    flow = {"soc": 50, "house": 600, "pv": 0, "ev": 0, "grid": grid, "battery": 0, "watched": [{"power": w, "soc": 80}]}
    c.ov.flow = lambda: flow
    return c


def test_holds_while_the_watched_one_sends_out():
    assert _with_watched(-5000, -4400).intents()["battery"]["intent"] == "hold"


def test_normal_when_it_rests():
    assert _with_watched(0, 600).intents()["battery"]["intent"] == "normal"


def test_normal_when_it_only_covers_part_of_the_house():
    assert _with_watched(-400, 200).intents()["battery"]["intent"] == "normal"


def test_following_the_house_leaves_the_watched_charge_out():
    # Tibber charges the Homevolt at 3.2 kW: the meter shows 3.2 kW + the house; ours cover the house only
    import asyncio

    from test_follow_house import _ctl as _fctl
    on = {"follow_house": True, "control": {"battery": "control"}, "battery_discharge_kw": 2.5}
    c = _fctl(on, grid=3200)
    flow = c.ov.flow()
    c.ov.flow = lambda: {**flow, "watched": [{"power": 3200, "soc": 40}]}
    asyncio.run(c.follow_tick())
    assert not c.sent  # nothing of the house to cover: no discharge into the Homevolt


def test_a_battery_following_the_meter_itself_holds_while_the_watched_one_charges():
    c = _ctl(0)
    flow = {"soc": 50, "house": 1300, "pv": 0, "ev": 0, "grid": 300, "battery": -4000, "watched": [{"power": 3200, "soc": 40}]}
    c.ov.flow = lambda: flow
    assert c.intents()["battery"]["intent"] == "hold"
    flow.update(battery=-1300, grid=3200)  # only the house now: covering it is fine
    c._watch_take = False
    assert c.intents()["battery"]["intent"] == "normal"
