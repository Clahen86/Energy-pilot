"""A guessed price never makes the battery hold back tonight on its own."""
from energy_pilot.engine import known_first


def test_a_dear_guess_counts_with_part_of_the_difference():
    rows = [{"price": 2.0}, {"price": 3.1}, {"price": 0.8}, {"price": 5.5, "est": True}, {"price": 1.0, "est": True}]
    out = known_first(rows)
    assert out[:3] == [2.0, 3.1, 0.8] and out[4] == 1.0
    assert abs(out[3] - (3.1 + 0.6 * 2.4)) < 1e-9


def test_weekend_before_a_dearer_monday_still_shows_the_gap():
    # #223: Sunday known at 0.08-0.0956, Monday guessed 0.18 - no longer flattened to 0.0956
    rows = [{"price": 0.08}] * 4 + [{"price": 0.0956}] + [{"price": 0.18, "est": True}] * 4
    mon = known_first(rows)[-1]
    assert mon > 0.14 and mon < 0.18


def test_only_guesses_are_kept_as_they_are():
    rows = [{"price": 4.0, "est": True}, {"price": 1.0, "est": True}]
    assert known_first(rows) == [4.0, 1.0]
