"""#402: Strømligning writes a tiny price as "7.5e-05" - a price, not unreadable text."""

from energy_pilot.pricefeed import state_price


def test_scientific_notation_is_a_price():
    assert state_price("7.5e-05") == 7.5e-05
    assert state_price("-1.2E-3") == -0.0012
    assert state_price("0.067") == 0.067
    assert state_price("6.72 p") == 0.0672
    assert state_price("5eur") == 5.0
    assert state_price("about") is None
