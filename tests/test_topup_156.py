"""#156: the rest of one level step bought next to the sun shows as the sun charging, not a grid charge."""
from datetime import datetime, timedelta, timezone

from energy_pilot.engine import Battery, Hour, plan_battery


def test_small_rest_is_sun_charge():
    t0 = datetime(2026, 12, 10, 9, tzinfo=timezone.utc)
    prices = [2.4, 2.31, 2.25, 2.2, 2.1, 2.7, 2.7, 2.6]
    sun = [0.0, 0.81, 0.85, 0.66, 0.0, 0.0, 0.0, 0.0]
    house = [0.7, 0.62, 0.58, 0.52, 0.6, 1.5, 1.45, 1.3]
    hours = [Hour(start=t0 + timedelta(hours=i), price=p, sell=0.0, sun=s, house=h)
             for i, (p, s, h) in enumerate(zip(prices, sun, house))]
    b = Battery(capacity_kwh=25.6, max_charge_kw=10, max_discharge_kw=12, min_soc=10, max_soc=100, efficiency=0.894,
                grid_charge=True, wear=0.027)
    plan = plan_battery(hours, 68.0, b)
    assert any(st.action == "charge_sun" for st in plan.steps)
    for st, h in zip(plan.steps, hours):
        if h.sun > h.house:
            assert st.action != "charge_grid", (st.start, st.action)
