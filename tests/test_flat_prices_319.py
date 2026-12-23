from datetime import datetime, timedelta, timezone

from energy_pilot.adapters import _park_minutes
from energy_pilot.engine import END_KEEP, Battery, Hour, plan_battery

# 22 Dec, Italy (#319): a lossy battery full at 17:00, flat prices - the house bought at 0.24 all evening
PR = [0.24, 0.24, 0.24, 0.24, 0.22, 0.22, 0.21, 0.20, 0.205, 0.194, 0.184, 0.181, 0.183, 0.197, 0.21, 0.244, 0.24, 0.235,
      0.219, 0.207, 0.197, 0.197, 0.208, 0.215, 0.226, 0.231, 0.22, 0.221, 0.226, 0.209, 0.21]


def test_a_full_battery_is_used_in_the_dear_evening():
    t0 = datetime(2026, 12, 22, 16, tzinfo=timezone.utc)
    hours = [Hour(t0 + timedelta(hours=i), p, 0.0, 0.5, 0.0) for i, p in enumerate(PR)]
    b = Battery(capacity_kwh=9.1, max_charge_kw=3, max_discharge_kw=3, min_soc=30, efficiency=0.819, wear=0.009)
    # a kept kWh valued at about what one used at 0.24 saves (0.208): it held - a little less, and it is used
    before = plan_battery(hours, 99, b, end_value=0.212)
    after = plan_battery(hours, 99, b, end_value=0.212 * END_KEEP)
    used = lambda p: sum(1 for s in p.steps[:4] if s.action == "discharge")
    assert used(before) == 0 and used(after) == 4


def test_the_parked_windows_stay_put_for_hours():
    q = datetime(2026, 12, 22, 20, 0)
    first = _park_minutes(q)
    assert all(_park_minutes(q + timedelta(minutes=15 * i)) == first for i in range(1, 16))
    assert first["park1_from"] == "06:00" and first["park2_to"] == "06:31"
