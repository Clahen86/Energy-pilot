from datetime import datetime, timedelta, timezone

from energy_pilot import setupcheck

NOW = datetime(2026, 12, 11, 20, tzinfo=timezone.utc)


class HA:
    def __init__(self, states):
        self.states = states


class Eng:
    now_slot = {"price": 2.5}


class Ov:
    def __init__(self, flow, roles, states, info=None):
        self._f, self._r, self.ha, self.price_info, self.engine, self.sun_source = flow, roles, HA(states), info or {}, Eng(), "sensor"

    def flow(self):
        return self._f

    def roles(self):
        return self._r


def _st(v, age_h=0):
    return {"state": str(v), "last_changed": (NOW - timedelta(hours=age_h)).isoformat()}


def test_all_well():
    roles = {"grid_power": "sensor.g", "house_power": "sensor.h", "battery_power": "sensor.b", "battery_soc": "sensor.s", "pv_power": "sensor.p", "solar_today": "sensor.f"}
    states = {"sensor.g": _st(1200), "sensor.h": _st(1000), "sensor.b": _st(200), "sensor.s": _st(55), "sensor.p": _st(0, 10), "sensor.f": _st(3)}
    got = {c["key"]: c for c in setupcheck.run(Ov({"grid": 1200, "house": 1000, "battery": 200, "pv": 0, "soc": 55}, roles, states), NOW)}
    assert all(c["ok"] for c in got.values()), got
    assert got["price"]["vals"]["p"] == 2.5


def test_sign_wrong_stale_and_twice():
    roles = {"grid_power": "sensor.g", "house_power": "sensor.g", "battery_power": "sensor.b", "battery_soc": "sensor.s"}
    states = {"sensor.g": _st(1500), "sensor.b": _st(-2000, 8), "sensor.s": _st(140)}
    got = {c["key"]: c for c in setupcheck.run(Ov({"grid": -1500, "house": 1500, "battery": 2000, "soc": 140}, roles, states), NOW)}
    assert got["balance"]["ok"] is False and got["balance"]["goto"] == "roles"
    assert got["fresh"]["ok"] is False and "sensor.b" in got["fresh"]["vals"]["list"]
    assert got["soc"]["ok"] is False and got["twice"]["ok"] is False
