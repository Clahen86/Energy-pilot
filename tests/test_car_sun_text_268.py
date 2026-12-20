"""#268: the car charging on the sun ("Sun only") was said to charge "from the grid"."""
from types import SimpleNamespace

from energy_pilot.overview import Overview


def _ov(flow):
    ov = Overview.__new__(Overview)
    ov.engine = SimpleNamespace(result={"battery": {"now": "hold", "steps": [{}], "target": 60, "saving": 0}}, notes=[])
    ov.controller = SimpleNamespace(car_hold=False, car_house_only=False, can_block_sun=lambda: False)
    ov.flow = lambda: flow
    ov.sell_sun = lambda: False
    ov._not_discharging = lambda key: False
    return ov


def test_car_on_the_sun():
    assert _ov({"ev": 3800, "grid": -200, "pv": 5200}).engine_decision("en")["key"] == "CAR_SUN"


def test_car_from_the_grid():
    assert _ov({"ev": 6800, "grid": 2700, "pv": 3000}).engine_decision("en")["key"] == "CAR_GRID"
