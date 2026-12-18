"""#192: with two batteries the plan sees their level together - one full and the other lower never showed 99 %.
"Last full" counts when every battery has been at 99 % or more on its own."""
import time
from pathlib import Path

from energy_pilot.blend import BatteryLearner


def _learn():
    b = BatteryLearner({})
    b.s["last_full"] = time.time() - 9 * 86400
    return b


def test_one_full_isnt_enough():
    b = _learn()
    b.see(0, 90, 30 / 3600, packs=[{"soc": 99}, {"soc": 80}])
    assert b.days_since_full() > 8


def test_each_full_on_its_own_counts():
    b = _learn()
    b.see(0, 90, 30 / 3600, packs=[{"soc": 99}, {"soc": 80}])
    b.see(0, 90, 30 / 3600, packs=[{"soc": 95}, {"soc": 99.5}])
    assert b.days_since_full() < 0.01


def test_one_battery_as_before():
    b = _learn()
    b.see(0, 99, 30 / 3600, packs=[{"soc": 99}])
    assert b.days_since_full() < 0.01


def test_hint_in_the_panel():
    html = (Path(__file__).parents[1] / "energy_pilot/energy_pilot/frontend/index.html").read_text()
    assert "T_BATT_AC" in html and 'r === "battery_power"' in html


def test_each_battery_shown_on_its_own():
    from energy_pilot.blend import BatteryLearner

    b = BatteryLearner({})
    b.see(500, 60, 0.01, packs=[{"soc": 100}, {"soc": 20}])
    d = b.pack_days(2)
    assert d[0] == {"days": 0.0, "unseen": False} and d[1]["unseen"] is True
