"""#447: a charger told to stop (Easee without authorisation starts the moment a car is plugged in, and forgets a pause
sent while no car was in). The stop is sent again at plug-in, when the owner presses stop although "stop" was already
the order, and when power still flows after it - sent once more, then the owner is told."""

import asyncio
import time

import pytest

from energy_pilot import alerts as A
from energy_pilot import control as C

PAUSE = {"domain": "easee", "service": "action_command", "data": {"device_id": "dev1", "action_command": "pause"}}


class FakeHA:
    def __init__(self):
        self.states, self.sent, self.on_state, self.config = {}, [], [], {}

    async def call_service(self, domain, service, data, response=False):
        self.sent.append((domain, service, dict(data)))


class FakeOV:
    def __init__(self):
        self.settings = {}
        self.fl = {"plug": False, "ev": 0.0, "cars": None}

    def flow(self):
        return self.fl

    def role(self, r):
        return {"ev_power": "sensor.charger_a_power", "ev_plug": "sensor.charger_a_status"}.get(r)


def ctl():
    ha, ov = FakeHA(), FakeOV()
    c = C.Controller.__new__(C.Controller)
    c.ha, c.ov, c.engine, c.last, c.log, c.drift = ha, ov, None, {}, {}, {}
    c.platforms = {"car": "easee"}
    c.testing = set()
    c.intents = lambda **_k: {"car": {"intent": "stop", "ctx": {"current": 16}}}
    c.mode = lambda part: "control"
    c.calls = lambda part, w: [dict(PAUSE, data=dict(PAUSE["data"]))]
    c.blocked = lambda part: None
    c.axle_hold = lambda part: False
    c.car_parts = lambda: []
    c._restore = lambda part, intent: []
    return c, ha, ov


@pytest.fixture
def fast(monkeypatch):
    async def _fast(_s):
        return None
    monkeypatch.setattr(C.asyncio, "sleep", _fast)  # (the wait for a read-back)


def pauses(ha):
    return sum(1 for d, s, x in ha.sent if d == "easee" and x.get("action_command") == "pause")


def test_plug_in_sends_the_stop_again(fast):
    c, ha, ov = ctl()
    asyncio.run(c.tick(("car",)))  # unplugged: stop sent once
    assert pauses(ha) == 1
    asyncio.run(c.tick(("car",)))  # nothing new
    assert pauses(ha) == 1
    ov.fl = {"plug": True, "ev": 0.0, "cars": None}
    asyncio.run(c.tick(("car",)))  # the car came in: the pause again, at once
    assert pauses(ha) == 2
    assert c.log["car"][0]["resent_last"]["why"] == "plugged"
    asyncio.run(c.tick(("car",)))
    assert pauses(ha) == 2


def test_stop_pressed_is_sent_although_already_the_order(fast):
    c, ha, ov = ctl()
    ov.fl = {"plug": True, "ev": 0.0, "cars": None}
    asyncio.run(c.tick(("car",)))
    assert pauses(ha) == 1
    c.stop_pressed("car")
    asyncio.run(c.tick(("car",)))
    assert pauses(ha) == 2
    assert c.log["car"][0]["resent_last"]["why"] == "pressed"


def test_still_charging_is_sent_again_then_told(fast):
    c, ha, ov = ctl()
    ov.fl = {"plug": True, "ev": 0.0, "cars": None}
    asyncio.run(c.tick(("car",)))
    ov.fl = {"plug": True, "ev": 11000.0, "cars": None}  # it started anyway
    asyncio.run(c.tick(("car",)))  # just sent: waits for the charger first
    assert pauses(ha) == 1
    c.last["car"]["t"] = time.time() - 80
    asyncio.run(c.tick(("car",)))  # still drawing: once more
    assert pauses(ha) == 2
    assert c.log["car"][0]["resent_last"]["why"] == "still_on"
    assert c.car_still_on() == {}  # not told yet
    c.last["car"]["t"] = time.time() - 80
    asyncio.run(c.tick(("car",)))  # still drawing after the second stop: told, not sent every minute
    assert pauses(ha) == 2
    assert c.car_still_on()["car"]["w"] == 11000
    c.last["car"]["t"] = time.time() - 700
    asyncio.run(c.tick(("car",)))  # but tried again now and then
    assert pauses(ha) == 3
    ov.fl = {"plug": True, "ev": 0.0, "cars": None}  # stopped at last
    asyncio.run(c.tick(("car",)))
    assert c.car_still_on() == {}


def test_guessed_power_and_shadow_say_nothing(fast):
    c, ha, ov = ctl()
    ov.fl = {"plug": True, "ev": 11000.0, "ev_est": True, "cars": None}
    asyncio.run(c.tick(("car",)))
    c.last["car"]["t"] = time.time() - 300
    asyncio.run(c.tick(("car",)))
    assert pauses(ha) == 1  # a guess isn't a measurement
    s, sha, sov = ctl()
    s.mode = lambda part: "shadow"
    sov.fl = {"plug": True, "ev": 11000.0, "cars": None}
    asyncio.run(s.tick(("car",)))
    asyncio.run(s.tick(("car",)))
    assert sha.sent == [] and s.car_still_on() == {}


def test_extra_charger_uses_its_own_power():
    c, ha, ov = ctl()
    c.car_parts = lambda: ["car2"]
    c.intents = lambda **_k: {"car": {"intent": "stop", "ctx": {}}, "car2": {"intent": "stop", "ctx": {}}}
    ov.fl = {"plug": False, "ev": 7000.0, "cars": [{"plug": True, "power": 7000.0}]}
    assert c._car_now("car", ov.fl) == (False, 0.0)
    assert c._car_now("car2", ov.fl) == (True, 7000.0)


def test_plug_sensor_change_starts_a_car_round_soon(monkeypatch):
    c, ha, ov = ctl()
    monkeypatch.setattr(C.Controller, "PLUG_SETTLE_S", 0.01)
    c.watch_plugs()
    assert ha.on_state == [c._on_plug]
    c.watch_plugs()
    assert len(ha.on_state) == 1
    ran = []

    async def tick(parts=None):
        ran.append(parts)

    c.tick = tick
    c._plug_ents = {"sensor.charger_a_status"}

    async def main():
        c._on_plug("sensor.other", {"state": "a"}, {"state": "b"})
        c._on_plug("sensor.charger_a_status", {"state": "disconnected"}, {"state": "disconnected"})
        c._on_plug("sensor.charger_a_status", {"state": "disconnected"}, {"state": "awaiting_start"})
        c._on_plug("sensor.charger_a_status", {"state": "awaiting_start"}, {"state": "charging"})  # one round for both
        await asyncio.sleep(0.05)

    asyncio.run(main())
    assert ran == [("car",)]


def test_owner_is_told_in_every_language():
    c, ha, ov = ctl()
    c.car_still = {"car": {"since": 1, "tries": 1, "w": 9000, "warn": True}}
    ov.ha, ov.controller, ov.engine = ha, c, None
    ov.price_info = {}
    al = A.Alerts(ov)
    found = [x for x in al.found(__import__("datetime").datetime.now()) if x[1] == "car_on"]
    assert found and found[0][2]["name"] == "The car"
    for lang, t in A.TEXT.items():
        assert "{name}" in t["car_on"] and t["car_word"], lang
    assert "car_on" in A.SERIOUS
