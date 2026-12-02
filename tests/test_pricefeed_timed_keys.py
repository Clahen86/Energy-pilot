"""Prices kept as one attribute per hour, the time as its name (pun_sensor, #85)."""
from datetime import datetime
from zoneinfo import ZoneInfo

from energy_pilot.pricefeed import parse

TZ = ZoneInfo("Europe/Rome")


def test_hour_named_attributes_are_read():
    attrs = {"state_class": "measurement", "friendly_name": "PUN",
             "2026-12-01 00:00:00+01:00": 0.216, "2026-12-01 01:00:00+01:00": 0.213, "2026-12-01 07:00:00+01:00": 0.2795}
    out = parse(attrs, TZ, datetime(2026, 12, 1, tzinfo=TZ))
    assert len(out) == 3
    assert out[datetime(2026, 12, 1, 7, tzinfo=TZ)] == 0.2795


def test_a_lone_date_attribute_is_not_a_price_list():
    assert parse({"last_update": "x", "2026-12-01 00:00:00+01:00": 0.2}, TZ, datetime(2026, 12, 1, tzinfo=TZ)) == {}
