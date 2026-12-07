"""#107: a car maker's cloud says "unplugged" or "full" for a reading - the car isn't stopped until that holds."""
from types import SimpleNamespace

from energy_pilot.control import Controller


def _ctl(cloud=True, on=True):
    c = Controller.__new__(Controller)
    c.ov = SimpleNamespace(ev_cloud=lambda: "sensor.enni_charging_state" if cloud else None)
    c._switched = {"car": {"on": on, "t": 0.0}}
    return c


STOP = {"charge": False, "current": 16, "sun": False, "why": "not_plugged"}


def test_a_blink_doesnt_stop_it():
    c = _ctl()
    assert c._cloud_grace(dict(STOP), True, now=1000)["charge"] is True
    assert c._cloud_grace(dict(STOP), True, now=1100)["why"] == "cloud_grace"
    assert c._cloud_grace(dict(STOP), True, now=1200)["charge"] is False  # held 3 minutes: it stops


def test_the_blink_over_starts_the_wait_again():
    c = _ctl()
    c._cloud_grace(dict(STOP), True, now=1000)
    c._cloud_grace({"charge": True, "current": 16, "why": "planned"}, True, now=1100)
    assert c._cloud_grace(dict(STOP), True, now=1250)["charge"] is True


def test_the_fuse_a_wall_charger_and_a_stopped_car_as_before():
    assert _ctl()._cloud_grace({**STOP, "why": "fuse"}, True, now=1000)["charge"] is False
    assert _ctl(cloud=False)._cloud_grace(dict(STOP), True, now=1000)["charge"] is False
    assert _ctl(on=False)._cloud_grace(dict(STOP), True, now=1000)["charge"] is False
    assert _ctl()._cloud_grace(dict(STOP), False, now=1000)["charge"] is False  # a charger that sets its current
