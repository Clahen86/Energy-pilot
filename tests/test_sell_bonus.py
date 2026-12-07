"""The Netherlands from 2027: the supplier's % bonus on the market price for export, in a window of hours."""
from pytest import approx

from energy_pilot.engine import sell_bonus


def test_bonus_in_its_hours_only_and_never_on_negative_prices():
    b = sell_bonus({"sell_bonus_pct": 10, "sell_bonus_from": 10, "sell_bonus_to": 16})
    assert b(12, 0.20) == approx(0.02)
    assert b(17, 0.20) == 0.0
    assert b(12, -0.05) == 0.0


def test_no_window_is_all_day_and_none_set_adds_nothing():
    assert sell_bonus({"sell_bonus_pct": 5})(3, 0.10) == approx(0.005)
    assert sell_bonus({})(12, 0.20) == 0.0
    assert sell_bonus({"sell_bonus_pct": 10, "sell_bonus_from": 22.0, "sell_bonus_to": 6.0})(23, 0.10) == approx(0.01)
