"""#308: a charger whose power a relay cuts (go-e behind a contactor) and a charger with no power sensor (a Leaf on a
plain relay) are judged right by the self-test."""
import asyncio

from energy_pilot.selftest import SelfTest, _expect_car
from test_selftest_offline import Ctl, Ov


def test_stop_counts_the_power_sensor_going_unavailable():
    base = {}
    assert _expect_car("stop", {"ev": 1183.07}, base) is False  # still the reading of a charging car
    assert _expect_car("stop", {"ev": None, "ev_gone": True}, base) is True  # the relay cut the charger's power
    assert _expect_car("stop", {"ev": 1183.07}, base) is True  # in between, the same reading frozen
    assert _expect_car("stop", {"ev": 1500.0}, base) is False  # a real new reading: charging


def test_an_unavailable_sensor_without_a_stop_is_still_no_data():
    assert _expect_car("start", {"ev": None, "ev_gone": True}, {}) is None


def test_a_charger_without_a_power_sensor_is_judged_on_the_grid():
    ctl, ov = Ctl({}), Ov()
    ctl.platforms = {}
    ov.settings = {"chargers": [{"name": "Leaf", "power": "", "plug": "binary_sensor.leaf", "switch": "switch.relay", "charger_kw": 3.7}]}
    flows = iter([{"grid": 1200, "cars": [{"plug": True, "power": None}]}] * 2 + [{"grid": 4600, "cars": [{"plug": True, "power": None}]}] * 99)
    ov.flow = lambda: next(flows)
    ctl.calls = lambda part, want: [{"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.relay"}}]
    t = SelfTest(ctl, ov)
    seen = []

    async def step(part, step, calls, check, wait_s, base):
        seen.append((step, check({"grid": 4600, "cars": [{"plug": True, "power": None}], "grid_measured": True}, base)))
    t._step = step
    t._result = lambda *a, **k: seen.append((a[1], k.get("why")))
    t._save = lambda **k: None
    asyncio.run(t._car_more(0, "car2"))
    assert seen[0] == ("start", True)  # 3.4 kW more on the grid: the Leaf charges
    assert ("low", "cloud_car") in seen and seen[-1][0] == "stop"
