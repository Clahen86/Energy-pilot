"""The Netherlands, 1 January 2027: net metering ends and the energy tax changes - a reminder around the change."""

from datetime import date
from types import SimpleNamespace

from energy_pilot.checks import nl_2027


def _eng(country):
    return SimpleNamespace(ha=SimpleNamespace(config={"country": country}))


def test_only_dutch_only_around_the_change_and_until_checked():
    x = nl_2027(_eng("NL"), {}, date(2027, 1, 5))
    assert x and x[0]["key"] == "nl_2027" and x[0]["dismiss"] == {"nl_2027_ok": True} and x[0]["goto"] == "bolt"
    assert nl_2027(_eng("BE"), {}, date(2027, 1, 5)) == []
    assert nl_2027(_eng("NL"), {"nl_2027_ok": True}, date(2027, 1, 5)) == []
    assert nl_2027(_eng("NL"), {}, date(2026, 12, 1)) == [] and nl_2027(_eng("NL"), {}, date(2027, 3, 1)) == []


def test_checked_can_be_saved():
    import re
    src = open("energy_pilot/energy_pilot/overview.py").read()
    assert re.search(r'"nl_2027_ok"', src)
