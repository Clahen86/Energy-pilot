"""#159: a house sensor that always says 0 (Luxpower's backup output) doesn't teach the grid's direction."""
from test_grid_sign import ov


def test_zero_house_gives_no_votes():
    o = ov()
    for _ in range(10):
        o._watch_grid(-2500, 0, 3000, 0, 0)  # house "0 W", sun 3 kW: no vote
    assert o.grid_sign_found() is None
