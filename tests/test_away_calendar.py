"""#131: a calendar picked for time away - its events are hours with nobody home, known before leaving."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot import away

TZ = ZoneInfo("Europe/London")


def test_parse_timed_and_whole_day_events():
    resp = {"calendar.family": {"events": [
        {"start": "2026-12-10T18:00:00+00:00", "end": "2026-12-10T23:00:00+00:00", "summary": "Out"},
        {"start": "2026-12-20", "end": "2027-01-03", "summary": "Holiday"},
        {"start": "bad", "end": "x"},
    ]}}
    ev = away.parse_events(resp, TZ)
    assert len(ev) == 2
    assert ev[1][0] == datetime(2026, 12, 20, tzinfo=TZ)


def test_slot_mostly_inside():
    ev = [(datetime(2026, 12, 10, 18, tzinfo=TZ), datetime(2026, 12, 10, 23, 10, tzinfo=TZ))]
    h = lambda hr: (datetime(2026, 12, 10, hr, tzinfo=TZ), datetime(2026, 12, 10, hr, tzinfo=TZ) + timedelta(hours=1))
    assert away.in_events(ev, *h(18)) and away.in_events(ev, *h(22))
    assert not away.in_events(ev, *h(23)) and not away.in_events(ev, *h(17))


def test_nothing_without_events():
    assert away.parse_events(None, TZ) == [] and away.parse_events({}, TZ) == []
    assert not away.in_events([], datetime(2026, 1, 1, tzinfo=TZ), datetime(2026, 1, 1, 1, tzinfo=TZ))


def test_someone_home():
    assert away.someone_home({"person.a": {"state": "home"}})
    assert not away.someone_home({"person.a": {"state": "not_home"}, "sensor.x": {"state": "home"}})


def test_role_only_when_chosen_and_calendars_offered():
    from energy_pilot.overview import ROLES, Overview

    assert "away_calendar" in ROLES

    class HA:
        states = {"calendar.family": {"state": "off", "attributes": {"friendly_name": "Family"}},
                  "sensor.x": {"state": "1", "attributes": {}}}

    ov = Overview.__new__(Overview)
    ov.ha, ov.settings, ov.detected = HA(), {}, {}
    assert ov.role("away_calendar") is None
    rows = ov.candidates()["away_calendar"]
    assert [r["entity_id"] for r in rows] == ["calendar.family"]
    ov.settings = {"roles": {"away_calendar": "calendar.family"}}
    assert ov.role("away_calendar") == "calendar.family"
