"""#326: the nightly test of its own settings replays past days with hours without a time zone; the battery handed to
it carried the balancing charge ("100 % by 07:00", with its zone) - comparing them was a TypeError every night."""

from datetime import datetime, timedelta, timezone

from energy_pilot.engine import Hour, target_levels


def test_a_zoned_target_on_unzoned_hours_is_left_out():
    t0 = datetime(2026, 1, 1)
    hours = [Hour(t0 + timedelta(hours=i), 0.2, 0.05, 0.5, 0.0) for i in range(24)]
    at = ((datetime(2026, 12, 24, 7, tzinfo=timezone.utc), 100.0),)
    assert target_levels(hours, (), at, 20.0) == {}


def test_a_zoned_target_on_zoned_hours_still_counts():
    t0 = datetime(2026, 12, 24, tzinfo=timezone.utc)
    hours = [Hour(t0 + timedelta(hours=i), 0.2, 0.05, 0.5, 0.0) for i in range(24)]
    req = target_levels(hours, (), ((t0 + timedelta(hours=7), 100.0),), 20.0)
    assert req.get(7) == 100.0
