"""#248: Eneco's free half hour is picked in its app each day - Energy Pilot says which half hour saves the most."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.powerdown import best_free

TZ = ZoneInfo("Europe/Amsterdam")


def test_the_dearest_use_wins_and_it_is_tomorrow():
    now = datetime(2026, 12, 25, 12, 0, tzinfo=TZ)
    t0 = datetime(2026, 12, 26, 0, 0, tzinfo=TZ)
    prices = {t0 + timedelta(minutes=15 * i): (0.40 if 72 <= i < 74 else 0.25) for i in range(96)}  # 18:00-18:30 dear
    prices.update({now.replace(minute=0) + timedelta(minutes=15 * i): 0.9 for i in range(4)})  # today: not picked
    house = [{"t": (t0 + timedelta(hours=h)).isoformat(), "kwh": 2.0 if h == 18 else 0.5} for h in range(24)]
    got = best_free(prices, house, now, TZ, 30, batt_kwh=2.5)
    assert datetime.fromisoformat(got["start"]) == t0 + timedelta(hours=18)
    assert got["worth"] == round(0.40 * 2.0 * 0.5 + 0.25 * 2.5, 2)  # the house's half hour + the battery filled


def test_nothing_without_a_forecast():
    now = datetime(2026, 12, 25, 12, 0, tzinfo=TZ)
    assert best_free({now: 0.3}, [], now, TZ) is None
