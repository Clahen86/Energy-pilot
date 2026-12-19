"""#260: a small reserve at the end of the hours the battery covers (a peak tariff's 07-20) for a surprise late in it."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

from energy_pilot.engine import Battery, Hour, peak_margin, plan_battery

T0 = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
HOURS = [Hour(start=T0 + timedelta(hours=i), price=0.3 if 1 <= i <= 13 else 0.2, sell=0.05, sun=0.0, house=0.6, length=1.0)
         for i in range(20)]
COVER = frozenset(h.start for h in HOURS[1:14])  # 07-20


def test_reserve_at_the_end_of_the_covered_hours():
    b = Battery(capacity_kwh=10, min_soc=10, cover=COVER)
    m = peak_margin(HOURS, b, 80, 0.4, T0)
    assert m == ((T0 + timedelta(hours=13), 18.0),)  # 2 x 0.4 kWh of 10 kWh = 8 %, kept until 19:00
    assert peak_margin(HOURS, replace(b, cover=frozenset()), 80, 0.4, T0) == ()  # no covered hours: nothing


def test_inside_the_reserve_late_in_the_period_it_may_be_used():
    b = Battery(capacity_kwh=10, min_soc=10, cover=COVER)
    assert peak_margin(HOURS, b, 15, 0.4, T0 + timedelta(hours=12)) == ()
    assert peak_margin(HOURS, b, 30, 0.4, T0 + timedelta(hours=13, minutes=5)) == ()  # the last hour: free to use


def test_plan_keeps_the_reserve_at_20():
    b = Battery(capacity_kwh=10, min_soc=10, cover=COVER, grid_charge=True)
    b = replace(b, at=peak_margin(HOURS, b, 60, 0.4, T0))
    p = plan_battery(HOURS, 60, b)
    assert p.steps[13].soc_start >= 17.9
