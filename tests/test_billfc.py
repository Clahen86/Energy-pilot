"""The month's bill expected: the last 14 days' rate for the days left, and each home's own tie to the season."""
import math
from datetime import date, datetime, timedelta, timezone

from energy_pilot import billfc

NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


def _days(n=20, bought=20.0, price=2.0, start=date(2026, 11, 18)):
    return {(start + timedelta(days=i)).isoformat(): {"cost": bought * price, "bought": bought, "sold": 0.0} for i in range(n)}


def test_rate_uses_the_last_fourteen_whole_days():
    r = billfc.rate(_days(), NOW.date())
    assert r["days"] == 14 and r["imp"] == 20.0 and abs(r["p_imp"] - 2.0) < 1e-9


def test_month_end_is_paid_so_far_plus_the_rate():
    out = billfc.month_end(_days(), NOW, 300.0, 100.0, 31)
    left = (date(2026, 12, 31) - NOW.date()).days + 1 - 0.5
    assert abs(out["whole"] - (300 + 40 * left + 100)) < 0.5
    assert out["lo"] < out["whole"] < out["hi"]


def test_too_few_days_leaves_the_old_way():
    assert billfc.month_end(_days(n=3, start=date(2026, 12, 4)), NOW, 300.0, 0.0, 31) is None


def test_a_home_without_a_tie_to_the_cold_gets_none():
    days = _days(n=40, start=date(2026, 10, 25))
    wx = {k: (5.0 + (i % 10), 1.0) for i, k in enumerate(sorted(days))}  # the cold varies, the buying doesn't
    assert billfc.learn(days, wx)["temp"] == 0.0


def test_a_home_that_buys_more_in_the_cold_learns_it():
    start = date(2026, 10, 1)
    days, wx = {}, {}
    for i in range(50):
        t = 12 - i * 0.25
        k = (start + timedelta(days=i)).isoformat()
        days[k] = {"cost": 0, "bought": 10 * math.exp(-0.06 * t) * (1 + 0.03 * ((i * 7) % 5 - 2)), "sold": 0}
        wx[k] = (t, 1.0 + (i % 3) * 0.2)
    assert billfc.learn(days, wx)["temp"] < -0.03


def test_normals_from_the_archive():
    n = billfc.parse_normals({"daily": {"time": ["2024-12-08", "2025-12-08"], "temperature_2m_mean": [2.0, 4.0],
                                        "shortwave_radiation_sum": [3.6, 7.2]}})
    assert n["12-08"] == (3.0, 1.5)
