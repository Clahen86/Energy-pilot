"""#118: Budget Energie bills each hour at its quarters' average - planned in whole hours then."""
from datetime import datetime, timedelta, timezone

from energy_pilot.overview import hourly


def test_quarters_become_the_hours_average():
    t0 = datetime(2026, 12, 7, 17, 0, tzinfo=timezone.utc)
    q = {t0 + timedelta(minutes=15 * i): v for i, v in enumerate([0.55, 0.57, 0.59, 0.61, 0.40, 0.40, 0.40, 0.40])}
    h = hourly(q)
    assert h == {t0: 0.58, t0 + timedelta(hours=1): 0.4}
