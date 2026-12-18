"""OCPP's "Status Connector" as the plug (#256): offered and found, a short drop-out keeps the last answer, and
"charge now" isn't held back by a plug nothing tells about."""

import time
from types import SimpleNamespace

from energy_pilot.carspeed import decide
from energy_pilot.chargers import is_plugged, text_plug
from energy_pilot.detect import charger_devices
from energy_pilot.overview import Overview


def _s(v):
    return {"state": v, "attributes": {}}


def test_text_status_is_a_plug():
    assert text_plug("sensor.charger_status_connector", _s("Preparing"))
    assert text_plug("sensor.charger_status", _s("Available"))
    assert not text_plug("sensor.charger_power", _s("Charging"))  # not named status
    assert not text_plug("sensor.charger_status", {"state": "3", "attributes": {"unit_of_measurement": "A"}})
    for v in ("Preparing", "Charging", "SuspendedEV", "SuspendedEVSE", "Finishing"):
        assert is_plugged(v)
    assert not is_plugged("Available")


def test_connector_chosen_before_the_box():
    states = {"sensor.charger_power": {"state": "0", "attributes": {"unit_of_measurement": "W", "device_class": "power"}},
              "sensor.charger_status": _s("Available"), "sensor.charger_status_connector": _s("Charging")}
    ents = [{"entity_id": e, "platform": "ocpp", "device_id": "d"} for e in states]
    got = charger_devices(ents, {}, states)
    assert got[0]["roles"]["ev_plug"] == "sensor.charger_status_connector"


def test_short_dropout_keeps_last():
    ov = SimpleNamespace()
    f = Overview._plug_now.__get__(ov)
    assert f("sensor.c", "Charging") is True
    assert f("sensor.c", "unavailable") is True
    ov._plug_last["sensor.c"] = (True, time.time() - 1000)
    assert f("sensor.c", "unknown") is False  # too long ago


def test_charge_now_without_known_plug():
    d = decide({"plug": None, "pv": 0, "house": 500, "grid": 500}, {}, False, True, 10.0, False)
    assert d["why"] != "not_plugged"
    d = decide({"plug": False, "pv": 0, "house": 500, "grid": 500}, {}, False, True, 10.0, False)
    assert d["why"] == "not_plugged"
