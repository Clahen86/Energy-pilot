"""An own tariff's period on one day of the week only (a free Sunday afternoon)."""
from datetime import datetime
from zoneinfo import ZoneInfo

from energy_pilot.sources import tou_price

TZ = ZoneInfo("Europe/London")
PLAN = {"default": 0.31, "periods": [{"from": "12:00", "to": "14:00", "days": "sun", "price": 0}]}


def test_the_period_counts_on_its_day():
    assert tou_price(PLAN, datetime(2026, 12, 6, 13, tzinfo=TZ)) == 0  # a Sunday


def test_not_on_other_days():
    assert tou_price(PLAN, datetime(2026, 12, 5, 13, tzinfo=TZ)) == 0.31  # the Saturday before
    assert tou_price(PLAN, datetime(2026, 12, 7, 13, tzinfo=TZ)) == 0.31  # Monday
