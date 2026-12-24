"""Away (the "Away" button): the plan counts on the house's standby use in those days - the day home is normal."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from energy_pilot import away

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 24, 10, 30, tzinfo=TZ)


def test_standby_is_the_quietest_hour_ahead():
    assert away.standby([0.9, 0.3, 0.25, 1.4]) == 0.25
    assert away.standby([]) is None


def test_on_now_open_and_off_again():
    p = away.change({}, {"on": True}, NOW)
    assert len(p) == 1 and p[0]["to"] is None
    st = away.state({"away": p}, NOW)
    assert st["on"] and st["until"] is None and st["periods"] == []
    (a, b), = away.spans({"away": p}, NOW)
    assert a <= NOW < b and b - NOW >= timedelta(days=away.OPEN_DAYS - 1)
    assert away.change({"away": p}, {"on": True}, NOW) == p  # pressed twice: still one
    assert away.change({"away": p}, {"on": False}, NOW) == []


def test_until_sets_the_day_home_and_starts_it_when_off():
    p = away.change({}, {"until": "2027-01-02"}, NOW)
    assert away.state({"away": p}, NOW) == {"on": True, "until": "2027-01-02", "periods": []}
    (a, b), = away.spans({"away": p}, NOW)
    assert b == datetime(2027, 1, 2, tzinfo=TZ)  # home that morning: the day itself is planned as normal
    p = away.change({"away": p}, {"until": "2027-01-04"}, NOW)
    assert len(p) == 1 and p[0]["to"] == "2027-01-04"
    with pytest.raises(ValueError):
        away.change({}, {"until": "2026-12-24"}, NOW)  # home today: nothing to plan for
    with pytest.raises(ValueError):
        away.change({}, {"until": "soon"}, NOW)


def test_a_period_ahead_starts_at_its_midnight_and_drops_out_when_over():
    p = away.change({}, {"add": {"from": "2027-02-10", "to": "2027-02-17"}}, NOW)
    st = away.state({"away": p}, NOW)
    assert not st["on"] and st["periods"] == [{"from": "2027-02-10", "to": "2027-02-17"}]
    (a, b), = away.spans({"away": p}, NOW)
    assert a == datetime(2027, 2, 10, tzinfo=TZ)
    later = datetime(2027, 2, 12, 9, tzinfo=TZ)
    assert away.state({"away": p}, later)["on"]
    assert away.keep({"away": p}, datetime(2027, 2, 17, 0, 1, tzinfo=TZ)) == []  # home: gone by itself
    assert away.change({"away": p}, {"remove": "2027-02-10"}, NOW) == []
    with pytest.raises(ValueError):
        away.change({}, {"add": {"from": "2027-02-10", "to": "2027-02-09"}}, NOW)


def test_slot_mostly_inside():
    ev = [(datetime(2026, 12, 10, 18, tzinfo=TZ), datetime(2026, 12, 10, 23, 10, tzinfo=TZ))]
    h = lambda hr: (datetime(2026, 12, 10, hr, tzinfo=TZ), datetime(2026, 12, 10, hr, tzinfo=TZ) + timedelta(hours=1))
    assert away.in_spans(ev, *h(18)) and away.in_spans(ev, *h(22))
    assert not away.in_spans(ev, *h(23)) and not away.in_spans(ev, *h(17))


def test_bad_stored_periods_are_left_out():
    s = {"away": [{"from": "x"}, "y", {"from": "2026-12-20", "to": "2026-12-22"}, {"from": "2026-12-23T08:00", "to": "2026-12-27"}]}
    assert away.keep(s, NOW) == [{"from": "2026-12-23T08:00", "to": "2026-12-27"}]
    assert away.state(s, NOW)["on"]


def test_kept_by_the_settings_store(tmp_path):
    """The button's periods really are saved (1.45.0 dropped them: "away" wasn't a known setting)."""
    from energy_pilot.overview import Overview

    class HA:
        states, config = {}, {"time_zone": "Europe/Copenhagen"}

    o = Overview(HA(), tmp_path)
    o.save({"away": away.change(o.settings, {"on": True}, NOW)}, "app")
    assert away.state(o.settings, NOW)["on"]
    o2 = Overview(HA(), tmp_path)  # after a restart too
    assert away.state(o2.settings, NOW)["on"]
