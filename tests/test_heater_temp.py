"""A water heater with its tank temperature measured: never too cold, rests as long as the tank holds, heats ahead."""
import asyncio
from datetime import datetime, timedelta

from energy_pilot.engine import Hour
from energy_pilot.things import MIN_C, Things

T0 = datetime(2026, 11, 22, 0, 0)
ST = {"things": [{"id": "h", "kind": "heater", "switch": "switch.vvb", "temp": "water_heater.vvb"}]}


class HA:
    def __init__(self, cur=60.0, target=55.0):
        self.states = {"switch.vvb": {"state": "on"},
                       "water_heater.vvb": {"state": "eco", "attributes": {"temperature": target, "current_temperature": cur, "max_temp": 70}}}
        self.calls = []

    async def call_service(self, d, s, data, response=False):
        self.calls.append((d, s, dict(data)))
        if s in ("turn_on", "turn_off"):
            self.states[data["entity_id"]]["state"] = "on" if s == "turn_on" else "off"
        if d == "water_heater":
            self.states["water_heater.vvb"]["attributes"]["temperature"] = data["temperature"]


def _day():
    prices = [1.0] * 24
    for h, p in ((17, 3.0), (18, 3.2), (19, 3.1), (20, 2.9), (21, 2.8), (16, 2.7), (22, 2.6), (8, 2.5)):
        prices[h] = p
    return [Hour(T0 + timedelta(hours=i), p, 0.05, 0.5, 0.0) for i, p in enumerate(prices)]


def test_too_cold_while_resting_heats_again():
    th = Things({})
    th.plan(ST, _day(), T0, {}, {}, None)
    ha = HA(cur=50)
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=17, minutes=1), 3.0, 0.05, 100))
    assert ha.states["switch.vvb"]["state"] == "off"
    ha.states["water_heater.vvb"]["attributes"]["current_temperature"] = MIN_C - 0.5
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=17, minutes=30), 3.0, 0.05, 100))
    assert ha.states["switch.vvb"]["state"] == "on"
    assert th.view(ST, T0 + timedelta(hours=17, minutes=31))[0]["status"] == "cold"


def test_learns_how_fast_it_cools_and_rests_as_long_as_it_holds():
    th = Things({})
    s = th.st("h")
    th._learn_cooling(s, 62.0, T0, resting=True)
    th._learn_cooling(s, 60.0, T0 + timedelta(hours=4), resting=False)  # 2 °C in 4 h
    assert s["cool"] == 0.5
    s["temp"] = 60.0
    assert th.off_budget("h") == 8  # (60 - 45) / 0.5 = 30 h: at most 8
    p = th.plan(ST, _day(), T0, {}, {}, None)[0]
    assert len(p["off"]) > 4  # more than the 4 hours of before
    s["cool"], s["temp"] = 5.0, 55.0
    assert th.off_budget("h") == 2.0


def test_heats_ahead_of_a_rest_and_gives_the_target_back():
    th = Things({})
    th.plan(ST, _day(), T0, {}, {}, None)
    ha = HA(cur=55, target=55)
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=15, minutes=30), 1.0, 0.05, 100))  # cheap, the rest at 17
    assert ha.states["water_heater.vvb"]["attributes"]["temperature"] == 63
    assert th.view(ST, T0 + timedelta(hours=15, minutes=31))[0]["status"] == "pre_heat"
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=17, minutes=1), 3.0, 0.05, 100))  # the rest begins
    assert ha.states["water_heater.vvb"]["attributes"]["temperature"] == 55
    assert ha.states["switch.vvb"]["state"] == "off"


def test_without_a_measured_temperature_as_before():
    th = Things({})
    th.plan(ST, _day(), T0, {}, {}, None)
    ha = HA()
    del ha.states["water_heater.vvb"]["attributes"]["current_temperature"]
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=14, minutes=30), 1.0, 0.05, 100))
    assert ha.states["water_heater.vvb"]["attributes"]["temperature"] == 55  # no heating ahead
    assert th.off_budget("h") == 4


def test_a_long_rest_ends_when_the_temperature_cant_be_read():
    th = Things({})
    s = th.st("h")
    s["cool"], s["temp"] = 0.5, 60.0
    p = th.plan(ST, _day(), T0, {}, {}, None)[0]
    assert [datetime.fromisoformat(x).hour for x in p["off"]] == [8, 16, 17, 18, 19, 20, 21, 22]
    ha = HA(cur=58)
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=16, minutes=1), 3.0, 0.05, 100))
    assert ha.states["switch.vvb"]["state"] == "off"
    del ha.states["water_heater.vvb"]["attributes"]["current_temperature"]  # the sensor is gone
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=19), 3.0, 0.05, 100))
    assert ha.states["switch.vvb"]["state"] == "off"  # 3 h: as before
    asyncio.run(th.tick(ha, ST, T0 + timedelta(hours=20, minutes=30), 3.0, 0.05, 100))
    assert ha.states["switch.vvb"]["state"] == "on"  # past the 4 h of before: on
