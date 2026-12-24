"""#335: Helen (Finland) bills the month's third highest hour - any hours, the same day too - and a night hour (22-07)
counts at 80 % of what was bought."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot import powertariff as pt
from energy_pilot.engine import Battery, Hour, _peak_cost

TZ = ZoneInfo("Europe/Helsinki")
H = pt.FI_HELEN


def test_night_counts_at_80_percent():
    assert pt.share(H, datetime(2026, 12, 24, 23, 0, tzinfo=TZ)) == 0.8
    assert pt.share(H, datetime(2026, 12, 24, 6, 59, tzinfo=TZ)) == 0.8
    assert pt.share(H, datetime(2026, 12, 24, 7, 0, tzinfo=TZ)) == 1.0
    assert pt.share({}, datetime(2026, 12, 24, 23, 0, tzinfo=TZ)) == 1.0


def test_every_hour_kept_and_the_third_highest_billed():
    mp = pt.MonthPeak({})
    day = datetime(2026, 12, 3, 17, 0, tzinfo=TZ)
    for i, kw in enumerate([5.0, 4.0, 3.0, 2.0]):  # four hours the same day
        t = day + timedelta(hours=i)
        for m in (0, 10, 20, 30):
            mp.see(t + timedelta(minutes=m), kw * 1000, 60, True, 1.0, True)
    mp.see(day + timedelta(hours=5), 0, 60, True, 1.0, True)
    assert len(mp.days()) == 4 and mp.level(3) == 3.0 and mp.threshold(3) == 3.0


def test_a_night_hour_is_recorded_at_its_share():
    mp = pt.MonthPeak({})
    t = datetime(2026, 12, 3, 23, 0, tzinfo=TZ)
    for m in (0, 10, 20):
        mp.see(t + timedelta(minutes=m), 5000, 60, True, pt.share(H, t), True)
    mp.see(t + timedelta(hours=1), 0, 60, True, 0.8, True)
    assert list(mp.days().values()) == [4.0]


def test_the_plan_pays_only_when_the_third_highest_hour_rises():
    t0 = datetime(2026, 12, 3, 12, 0, tzinfo=TZ)
    hours = [Hour(start=t0 + timedelta(hours=i), price=0.1, sell=0.05, house=0, sun=0) for i in range(3)]
    b = Battery(capacity_kwh=10, peak_kw=3.0, peak_price=2.0, peak_n=3, peak_month="2026-12", peak_nth=True,
                peak_days=(("01-18", 6.0), ("02-18", 5.0), ("02-19", 3.0)))
    assert _peak_cost(hours, [4.0, 0.0, 0.0], b) == 2.0 * 3 * (4.0 - 3.0)  # 6, 5, 4: the third is 4 kW now
    assert _peak_cost(hours, [2.5, 0.0, 0.0], b) == 0.0  # under the third highest: free
    night = Battery(**{**b.__dict__, "peak_night": frozenset({hours[0].start}), "peak_share": 0.8})
    assert abs(_peak_cost(hours, [3.5, 0.0, 0.0], night)) < 1e-9  # 3.5 kW at night counts as 2.8
