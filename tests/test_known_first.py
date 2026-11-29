"""A guessed price never makes the battery hold back tonight on its own."""
from energy_pilot.engine import known_first


def test_a_dear_guess_is_capped_at_the_dearest_known_price():
    rows = [{"price": 2.0}, {"price": 3.1}, {"price": 0.8}, {"price": 5.5, "est": True}, {"price": 1.0, "est": True}]
    assert known_first(rows) == [2.0, 3.1, 0.8, 3.1, 1.0]


def test_only_guesses_are_kept_as_they_are():
    rows = [{"price": 4.0, "est": True}, {"price": 1.0, "est": True}]
    assert known_first(rows) == [4.0, 1.0]
