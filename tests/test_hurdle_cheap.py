"""The 7 % grid hurdle: kept for buys in dear hours (#100), dropped in the plan's cheapest quarter of slots."""
from datetime import datetime, timedelta

from energy_pilot.engine import Battery, Hour, end_price, plan_battery

T0 = datetime(2026, 12, 3, 8)


def _plan(price_of, eff=0.85):
    hours = [Hour(T0 + timedelta(hours=i), price_of((8 + i) % 24), 0.0, 1.5 if 17 <= (8 + i) % 24 < 21 else 0.6, 0.0) for i in range(40)]
    b = Battery(capacity_kwh=10, max_charge_kw=3, max_discharge_kw=3, min_soc=10, efficiency=eff)
    return plan_battery(hours, 40, b, end_value=end_price(hours, b))


def test_dear_noon_buy_still_held_back_100():
    p = _plan(lambda h: 5.0 if h < 6 else 6.01 if 11 <= h < 14 else 7.28 if 17 <= h < 21 else 6.0 if h >= 21 else 6.5)
    noon = [s for s in p.steps if s.action == "charge_grid" and 11 <= s.start.hour < 14]
    night = [s for s in p.steps if s.action == "charge_grid" and s.start.hour < 6]
    assert not noon and night


def test_thin_gain_in_cheapest_hours_is_taken():
    # night 1.00, evening 1.25 at 0.9 round trip: 1.00/0.9 = 1.11 < 1.25, a gain of ~11 %... minus 7 % hurdle on the
    # night price would still pass; make it thinner: 1.00 -> 1.17 (5 % after loss) - only charged without the hurdle
    p = _plan(lambda h: 1.0 if h < 6 else 1.17 if 17 <= h < 21 else 1.1, eff=0.9)
    assert any(s.action == "charge_grid" and s.start.hour < 6 for s in p.steps)
