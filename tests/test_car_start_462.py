"""#462: "Charge now" with "the car doesn't charge from the home battery": the battery gave 7 kW to the car for the minute and
a half it charged. It holds as soon as the car is told to start. #244: and no new plan every minute while both charge."""
import asyncio
import time

from test_foreign_car_hold import _ctl


def _own(ev=0):
    c = _ctl(ev, car_mode="control")
    c.ov.settings.update(car_not_battery=True, charger_kw=11, inverter_profile="marstek")
    c.last = {"car": {"intent": "charge", "mode": "control", "ctx": {"current": 16}}}
    c._car_go = {"car": time.time()}
    return c


def test_holds_before_the_car_draws_and_lets_go_when_it_never_does():
    c = _own()
    assert c.intents()["battery"]["intent"] == "hold"
    c._car_go["car"] = time.time() - 200
    assert c.intents()["battery"]["intent"] == "normal"


def test_one_that_can_be_limited_covers_the_house_only():
    c = _own()
    c.ov.settings["inverter_profile"] = _ctl(0).ov.settings["inverter_profile"]
    w = c.intents()["battery"]
    assert w["intent"] == "normal" and w["ctx"]["max_power_w"] == 800 and c.car_house_only


def test_not_without_the_choice_nor_when_stopped_or_in_shadow():
    c = _own()
    c.ov.settings["car_not_battery"] = False
    assert c.intents()["battery"]["intent"] == "normal"
    for change in ({"intent": "stop"}, {"mode": "shadow"}):
        c = _own()
        c.last["car"].update(change)
        assert c.intents()["battery"]["intent"] == "normal"


def test_a_car_on_the_suns_surplus_does_not_hold_it():
    c = _own()
    c.last["car"]["ctx"]["current"] = 6
    c.ov.flow = lambda: {"soc": 50, "house": 600, "pv": 6000, "ev": 0}
    assert c.intents()["battery"]["intent"] == "normal"


def test_the_battery_gets_its_round_right_after_the_chargers_even_when_the_orders_were_looked_at():
    c = _own()
    rounds = []

    async def _tick(parts):
        rounds.append(parts)
        if "battery" in parts:
            c._car_told = c._foreign_car(c.ov.flow())
    c._tick, c._car_told = _tick, False
    c.intents()  # a report or the timeline: sets car_hold
    asyncio.run(c.tick(("car",)))
    assert rounds == [("car",), ("battery",)]
    asyncio.run(c.tick(("car",)))
    assert rounds[2:] == [("car",)], "told once"
    c.last["car"]["intent"] = "stop"
    asyncio.run(c.tick(("car",)))
    assert rounds[-1] == ("battery",), "stopped: back at once"


def test_one_new_plan_when_a_car_starts_beside_a_charging_battery_244():
    c = _ctl(10800)
    c.engine.result["battery"]["steps"][0].update(action="charge_grid", soc=70, grid=3)
    f = {**c.ov.flow(), "battery": 3000}
    woke = []
    for _ in range(4):
        c.intents()
        woke.append(c.car_draws_changed(f))
    assert woke == [True, False, False, False] and not c.car_hold
    assert c.car_draws_changed({**f, "ev": 0}) is True
