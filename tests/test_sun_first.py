"""#85: a battery with a little room and more sun than fits - it fills first and sells after, instead of selling in
the quarters a cent dearer and storing in the others (which swapped every half hour)."""
from datetime import datetime, timedelta

from energy_pilot.engine import Battery, Hour, plan_battery

T0 = datetime(2026, 12, 8, 10, 0)


def _q(sells, sun=0.4, house=0.12):
    return [Hour(T0 + timedelta(minutes=15 * i), 0.24, s, house, sun, 0.25) for i, s in enumerate(sells)]


def test_fills_first_when_sell_prices_barely_differ():
    # sell 0.221 / 0.219 alternating: the same within a cent; 8 quarters of 0.28 kWh surplus, room for ~0.5 kWh
    hours = _q([0.221 if i % 2 == 0 else 0.219 for i in range(8)]) + [Hour(T0 + timedelta(hours=2, minutes=15 * i), 0.34, 0.31, 0.6, 0.0, 0.25) for i in range(8)]
    p = plan_battery(hours, soc_now=90, b=Battery(capacity_kwh=5, min_soc=20, grid_charge=False, efficiency=0.9))
    first = [s.action for s in p.steps[:2]]
    assert first[0] == "charge_sun", [s.action for s in p.steps]


def test_still_sells_first_for_a_clear_gain():
    # the first quarters pay far more (0.40 against 0.10 later): selling them first still wins
    hours = _q([0.40, 0.40, 0.10, 0.10, 0.10, 0.10, 0.10, 0.10]) + [Hour(T0 + timedelta(hours=2, minutes=15 * i), 0.34, 0.31, 0.6, 0.0, 0.25) for i in range(8)]
    p = plan_battery(hours, soc_now=90, b=Battery(capacity_kwh=5, min_soc=20, grid_charge=False, efficiency=0.9))
    assert p.steps[0].action == "hold"
