"""The away calendar and the people in Home Assistant are gone: the "Away" button is the one way (test_away.py)."""

from energy_pilot import away
from energy_pilot.overview import ROLES


def test_no_calendar_role_and_no_trackers():
    assert "away_calendar" not in ROLES
    assert not hasattr(away, "is_away") and not hasattr(away, "parse_events")
