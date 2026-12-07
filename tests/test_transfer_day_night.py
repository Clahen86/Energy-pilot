"""Outside Denmark: a day/night transfer price on top of spot (Finland: night 22-07 unless set)."""
from datetime import datetime, timezone

from energy_pilot import sources
from energy_pilot.pricefeed import now_price


def test_country_night_hours_and_own():
    s = {"transfer": {"day": 0.05, "night": 0.02}}
    assert sources.transfer_at(s, 23, "FI") == 0.02 and sources.transfer_at(s, 6, "FI") == 0.02
    assert sources.transfer_at(s, 7, "FI") == 0.05 and sources.transfer_at(s, 21, "FI") == 0.05
    assert sources.transfer_at(s, 6, "SE") == 0.05  # Sweden's night ends at 6
    own = {"transfer": {"day": 0.05, "night": 0.02, "from": 0, "to": 5}}
    assert sources.transfer_at(own, 23, "FI") == 0.05 and sources.transfer_at(own, 3, "FI") == 0.02


def test_nothing_set_changes_nothing():
    assert sources.transfer_at({}, 12, "FI") is None
    # the old three fields still count for who has them
    old = {"tariff": {"low": 0.01, "high": 0.03, "peak": 0.06}, "vat": 0}
    assert sources.consumer_price(100, 18, old, "FI") == round(0.1 + 0.06, 4)


def test_on_top_of_spot():
    s = {"transfer": {"day": 0.05, "night": 0.02}, "vat": 0}
    assert sources.consumer_price(100, 12, s, "FI") == 0.15
    assert sources.consumer_price(100, 2, s, "FI") == 0.12


def test_a_spot_sensor_gets_it_by_the_hour():
    st = {"sensor.nordpool": {"state": "0.10", "attributes": {}}}
    assert now_price(st, "sensor.nordpool", timezone.utc, 1.0, lambda t: 0.05, 0.0) == 0.15
