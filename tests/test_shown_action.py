"""A hold that buys nothing (the sun covers the house) runs the battery normally - shown as normal, not hold (#97)."""
from energy_pilot.engine import shown_action
from energy_pilot.timeline import next_step


def test_hold_the_sun_covers_is_shown_as_normal():
    assert shown_action({"action": "hold", "grid": -0.04}) == "discharge"
    assert shown_action({"action": "hold", "grid": 0.0}) == "discharge"


def test_real_hold_stays_hold():
    assert shown_action({"action": "hold", "grid": 0.5}) == "hold"  # buys the house from the grid: a real hold
    assert shown_action({"action": "hold", "grid": -0.3}, sells_sun=True) == "hold"  # sells the sun instead of storing it


def test_other_actions_unchanged():
    for a in ("charge_grid", "charge_sun", "discharge", "export"):
        assert shown_action({"action": a, "grid": 0.0}) == a


def test_next_step_skips_a_hold_the_sun_covers():
    res = {"battery": {"slot_min": 60, "steps": [
        {"t": "2026-12-03T10:00:00+01:00", "action": "discharge", "grid": 0},
        {"t": "2026-12-03T11:00:00+01:00", "action": "hold", "grid": -0.04},
        {"t": "2026-12-03T12:00:00+01:00", "action": "hold", "grid": 0.4},
    ]}}
    nxt = next_step(res)
    assert nxt["do"] == "hold" and nxt["t"].startswith("2026-12-03T12")
