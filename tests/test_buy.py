"""A home without a battery: what a 5 and a 10 kWh battery would have saved on its own days."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot import whatif
from energy_pilot.engine import Battery

TZ = ZoneInfo("Europe/Copenhagen")


def _days(n=10):
    out = []
    for d in range(n):
        day = datetime(2026, 11, 1, tzinfo=TZ) + timedelta(days=d)
        rows = []
        for h in range(24):
            price = 1.0 if h < 6 else 3.0 if 17 <= h < 21 else 2.0
            rows.append((f"{day.date()}T{h:02d}", {"price": price, "sell": 0.5, "house": 0.6, "sun": 0.0}))
        out.append(rows)
    return out


def test_a_battery_would_save_and_a_bigger_one_more():
    r = whatif.compute_buy(_days(), Battery(capacity_kwh=0.1, wear=0.0), TZ)
    s5, s10 = r["sizes"]["5"], r["sizes"]["10"]
    assert 0 < s5["month"] <= s10["month"] and abs(s5["year"] - s5["month"] * 12) <= 12


def test_too_few_days_says_nothing():
    assert whatif.compute_buy(_days(3), Battery(), TZ) is None
