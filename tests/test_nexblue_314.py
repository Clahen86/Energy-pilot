"""#314: NexBlue - a cable lock as the plug sensor, and the charger's lifetime meter as the session."""

from energy_pilot import chargers
from energy_pilot.carlist import _plugged

LOCK = "binary_sensor.nexblue_cable_lock_state"
METER = "sensor.nexblue_energi"


def _st(lock, kwh):
    return {LOCK: {"state": lock, "attributes": {"device_class": "lock"}},
            METER: {"state": str(kwh), "attributes": {"unit_of_measurement": "kWh", "state_class": "total"}}}


def test_a_locked_cable_is_a_car_plugged_in():
    assert chargers.is_plugged(chargers.plug_value({"state": "off", "attributes": {"device_class": "lock"}}))
    assert not chargers.is_plugged(chargers.plug_value({"state": "on", "attributes": {"device_class": "lock"}}))
    assert chargers.is_plugged(chargers.plug_value({"state": "on", "attributes": {"device_class": "plug"}}))  # as before
    assert _plugged({"state": "off", "attributes": {"device_class": "lock"}}, LOCK) is True


def test_lifetime_meter_is_no_session():
    assert chargers.session(_st("on", 655.18), METER, LOCK) == 0.0  # car out: nothing this charge, not 655
    assert chargers.session(_st("off", 655.18), METER, LOCK) is None  # in, no mark yet: not known
    assert chargers.session(_st("off", 661.4), METER, LOCK, mark=655.2) == 6.2  # counted from the plug-in
    assert chargers.session(_st("off", 12.5), METER, LOCK) == 12.5  # a real session meter: as before
