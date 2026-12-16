"""#229: the page shows when the battery was last full and when the balancing charge to 100 % is due."""
import time
from types import SimpleNamespace

from energy_pilot.blend import BatteryLearner
from energy_pilot.engine import Engine, FULL_EVERY_D


def _eng(settings, state):
    e = Engine.__new__(Engine)
    e.ov = SimpleNamespace(settings=settings)
    e.batt_learn = BatteryLearner(state)
    e.battery_type = lambda: {"type": "lfp"}
    return e


def test_due_counts_down_from_last_full():
    e = _eng({}, {"battery_learned": {"last_full": time.time() - 5 * 86400}})
    f = e.full_info()
    assert round(f["days"]) == 5 and round(f["due"]) == FULL_EVERY_D - 5 and not f["unseen"]
    assert e.grid_max_soc("lfp") == 95.0


def test_due_now_after_14_days_and_limit_goes_to_100():
    e = _eng({}, {"battery_learned": {"last_full": time.time() - 15 * 86400}})
    assert e.full_info()["due"] == 0 and e.grid_max_soc("lfp") == 100.0


def test_no_due_when_charged_to_100_anyway():
    e = _eng({"battery_grid_max": 100}, {"battery_learned": {"last_full": time.time() - 3 * 86400}})
    assert e.full_info()["due"] is None


def test_unseen_until_a_full_battery_is_seen():
    st = {}
    e = _eng({}, st)
    assert e.full_info()["unseen"]
    e.batt_learn.see(0, 100, 30 / 3600)
    assert not e.full_info()["unseen"]
