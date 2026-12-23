"""#324: the page said the next charge goes to 100 % (cell balancing, 14 days without a full battery), but the plan
only allowed 100 % and stopped at 91 %. Now the balancing charge is a target: 100 % by 7 in the morning."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot.engine import Battery, Hour, balance_target, plan_battery

TZ = timezone(timedelta(hours=1))


def _eng(days, limit=95):
    return SimpleNamespace(grid_max_soc_set=lambda k: limit, batt_learn=SimpleNamespace(days_since_full=lambda: days))


def test_due_gives_100_by_seven():
    now = datetime(2026, 12, 23, 14, 25, tzinfo=TZ)
    assert balance_target(_eng(15), "lfp", now, True) == (datetime(2026, 12, 24, 7, tzinfo=TZ), 100.0)
    assert balance_target(_eng(3), "lfp", now, True) is None  # not due
    assert balance_target(_eng(15, 100), "lfp", now, True) is None  # charged to 100 anyway
    assert balance_target(_eng(15), "lfp", now, False) is None  # no charging from the grid


def test_the_plan_reaches_100():
    t0 = datetime(2026, 12, 24, 0, tzinfo=TZ)
    pr = [0.15, 0.17, 0.16, 0.15, 0.14, 0.14, 0.18, 0.23] + [0.27] * 16
    hours = [Hour(t0 + timedelta(hours=i), p, 0.0, 1.0, 0.0) for i, p in enumerate(pr)]
    b = Battery(capacity_kwh=27.7, max_charge_kw=10, max_discharge_kw=10, min_soc=5, grid_max_soc=100, efficiency=0.93, wear=0.01,
                at=((t0 + timedelta(hours=7), 100.0),))
    p = plan_battery(hours, 5, b, end_value=0.1)
    assert max(s.soc_end for s in p.steps if s.start < t0 + timedelta(hours=7)) >= 99.5
