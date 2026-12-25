"""#214: a 30.1 kWh battery never full since Energy Pilot took over - the measured size drifted lower day by day, and
the warning couldn't be put away. Long runs only, full ones counting most; suggested only when it can be trusted."""

import time

from energy_pilot.blend import BatteryLearner


def run(bl, way, kwh, a, b):
    """One run from level a to b taking kwh, in 30-second steps, then a rest to close it."""
    n = 60
    w = (1 if way == "in" else -1) * kwh / (n * 30 / 3600) * 1000
    for i in range(n):
        bl.see(w, a + (b - a) * i / n, 30 / 3600)
    bl.see(0.0, b, 30 / 3600)


def test_long_runs_give_the_size_short_ones_dont_decide():
    bl = BatteryLearner({})
    for _ in range(3):
        run(bl, "in", 0.301 * 60 / 0.95, 30, 90)
        run(bl, "out", 0.301 * 60 * 0.95, 90, 30)
    assert abs(bl.capacity() - 30.1) < 0.3


def test_only_suggested_when_it_can_be_trusted():
    bl = BatteryLearner({})
    for _ in range(10):
        run(bl, "in", 18.0, 30, 90)
        run(bl, "out", 17.0, 90, 30)
    assert bl.capacity() is not None and not bl.reliable()  # never seen full
    bl.s["last_full"] = time.time() - 3 * 86400
    assert bl.reliable()
    bl.s["last_full"] = time.time() - 20 * 86400  # full three weeks ago: the level may have drifted
    assert not bl.reliable()
