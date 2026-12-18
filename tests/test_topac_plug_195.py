"""TOPAC EVE01 via Shelly (#195): its status list is the plug - "charger_free" is no car, and the charger is found."""

from energy_pilot.chargers import is_plugged, state_plug
from energy_pilot.detect import charger_devices

OPTS = ["charger_free", "charger_insert", "charger_free_fault", "charger_wait", "charger_charging", "charger_pause",
        "charger_end", "charger_fault"]


def test_free_is_no_car():
    got = {o: is_plugged(o) for o in OPTS}
    assert got == {"charger_free": False, "charger_insert": True, "charger_free_fault": False, "charger_wait": True,
                   "charger_charging": True, "charger_pause": True, "charger_end": True, "charger_fault": True}


def test_the_status_list_is_a_plug():
    assert state_plug({"device_class": "enum", "options": OPTS})
    assert not state_plug({"device_class": "enum", "options": ["eco", "boost"]})  # a mode list is no plug
    assert not state_plug({"options": OPTS})  # only an enum


def test_shelly_charger_found_by_its_device():
    states = {"sensor.ev_charger_power": {"state": "0.0", "attributes": {"unit_of_measurement": "kW", "device_class": "power"}},
              "sensor.ev_charger_charger_state": {"state": "charger_free", "attributes": {"device_class": "enum", "options": OPTS}},
              "sensor.ev_charger_session_energy": {"state": "3.2", "attributes": {"unit_of_measurement": "kWh"}},
              "sensor.plug_kitchen_power": {"state": "5", "attributes": {"unit_of_measurement": "W", "device_class": "power"}}}
    ents = [{"entity_id": e, "platform": "shelly", "device_id": "dev1" if "ev_charger" in e else "dev2"} for e in states]
    got = charger_devices(ents, {"dev1": {"name": "EV Charger"}}, states)
    assert len(got) == 1 and got[0]["roles"]["ev_plug"] == "sensor.ev_charger_charger_state"
    assert got[0]["roles"]["ev_power"] == "sensor.ev_charger_power" and got[0]["roles"]["ev_session"] == "sensor.ev_charger_session_energy"
