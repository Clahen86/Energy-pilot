"""#119: battery 1 a helper adding up the three Marsteks that were then added one by one - all counted twice."""
from energy_pilot import batteries


def test_battery_1_the_others_added_up_is_seen():
    st = {}
    for i in range(130):
        w = 600 + i * 10
        batteries.watch_sum(st, 3 * w + 40, [w, w, w])
    assert batteries.is_sum(st)


def test_resting_or_different_batteries_prove_nothing():
    st = {}
    for _ in range(200):
        batteries.watch_sum(st, 0, [0, 0, 0])
    assert not batteries.is_sum(st)
    for i in range(200):
        batteries.watch_sum(st, 1200, [500, 500 + i, 300])
    assert not batteries.is_sum(st)
    assert not batteries.is_sum({})
