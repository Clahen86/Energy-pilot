"""Chargers whose controls sit on a device next to them, Easees sharing a circuit, on/off chargers (28 November).

The device structures come from the integrations' own code and their users' issues: Zaptec 0.8 (charger under its
installation, #278/#309), Zaptec 0.7 (charger - circuit - installation), OCPP with connector devices under the
station, Easee's site and circuit on its status sensor."""

from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot import control as C


def _ctl(platform, devices, entities, car_device):
    c = C.Controller.__new__(C.Controller)
    c.ov = SimpleNamespace(settings={})
    c._devices = devices
    c.platforms = {"car": platform}
    c.car_device = car_device
    c.car_devices = {}
    own = [e["entity_id"] for e in entities if e.get("device_id") == car_device and e["entity_id"].split(".")[0] != "sensor"]
    c.entities = {"car": sorted(own), "battery": []}
    c._charger_relatives(entities)
    return c


def _e(entity_id, device, platform, tk=None):
    return {"entity_id": entity_id, "device_id": device, "platform": platform, "translation_key": tk}


def test_zaptec_08_current_from_its_installation():
    devices = {"inst": {"via_device_id": None}, "chg": {"via_device_id": "inst"}}
    ents = [_e("button.garage01_resume_charging", "chg", "zaptec"), _e("button.garage01_stop_charging", "chg", "zaptec"),
            _e("number.garage_available_current", "inst", "zaptec"), _e("sensor.garage01_total_charge_power", "chg", "zaptec")]
    c = _ctl("zaptec", devices, ents, "chg")
    assert "number.garage_available_current" in c.entities["car"]
    calls = adapters.charger_calls("charge", c.entities["car"], "zaptec", 10)
    assert calls[0]["data"] == {"entity_id": "number.garage_available_current", "value": 10}


def test_zaptec_07_two_steps_up_and_in_german():
    devices = {"inst": {"via_device_id": None}, "circ": {"via_device_id": "inst"}, "chg": {"via_device_id": "circ"}}
    ents = [_e("button.garage01_laden_fortsetzen", "chg", "zaptec", "resume_charging"),
            _e("button.garage01_laden_stoppen", "chg", "zaptec", "stop_charging"),
            _e("number.garage_verfugbarer_strom", "inst", "zaptec", "available_current")]
    adapters.ALIASES = {e["entity_id"]: adapters.alias_for(e["entity_id"], e["translation_key"]) for e in ents}
    try:
        c = _ctl("zaptec", devices, ents, "chg")
        assert "number.garage_verfugbarer_strom" in c.entities["car"]
    finally:
        adapters.ALIASES = {}


def test_a_charger_with_everything_on_itself_is_left_as_it_was():
    devices = {"goe": {"via_device_id": None}, "other": {"via_device_id": "goe"}}
    ents = [_e("number.goe_amp", "goe", "goecharger_api2"), _e("select.goe_frc", "goe", "goecharger_api2"),
            _e("number.other_amp", "other", "goecharger_api2")]
    c = _ctl("goecharger_api2", devices, ents, "goe")
    assert c.entities["car"] == ["number.goe_amp", "select.goe_frc"]


def test_ocpp_two_connectors():
    devices = {"cp": {"via_device_id": None}, "c1": {"via_device_id": "cp"}, "c2": {"via_device_id": "cp"}}
    ents = [_e("number.cp_maximum_current", "cp", "ocpp"),
            _e("switch.cp_connector_1_charge_control", "c1", "ocpp"), _e("switch.cp_connector_2_charge_control", "c2", "ocpp")]
    # the car's sensor on connector 1: its own start/stop, the station's current
    c = _ctl("ocpp", devices, ents, "c1")
    assert c.entities["car"] == ["number.cp_maximum_current", "switch.cp_connector_1_charge_control"]
    # the car's sensor on the station: two connectors could be meant - none is guessed
    c = _ctl("ocpp", devices, ents, "cp")
    assert c.entities["car"] == ["number.cp_maximum_current"]


def test_ocpp_one_connector_flat_as_before():
    devices = {"cp": {"via_device_id": None}}
    ents = [_e("number.evbox_maximum_current", "cp", "ocpp"), _e("switch.evbox_charge_control", "cp", "ocpp")]
    c = _ctl("ocpp", devices, ents, "cp")
    assert c.entities["car"] == ["number.evbox_maximum_current", "switch.evbox_charge_control"]


def _easee(circuits):
    c = C.Controller.__new__(C.Controller)
    c.platforms = {"car": "easee"}
    c.car_device = "e1"
    c.car_devices = {}
    c._ent_reg = {f"sensor.easee_{d}_status": {"device_id": d, "platform": "easee", "translation_key": "easee_status"} for d in circuits}
    c.ha = SimpleNamespace(states={f"sensor.easee_{d}_status": {"state": "charging", "attributes": {"site_id": 7, "circuit_id": cid}}
                                   for d, cid in circuits.items()})
    return c


def test_easee_alone_on_its_circuit_as_before():
    assert _easee({"e1": 100})._shared_circuit("car") is False
    calls = adapters.charger_calls("charge", [], "easee", 16, "dev", shared_circuit=False)
    assert any(c["service"] == "set_circuit_dynamic_limit" for c in calls)


def test_easee_sharing_its_circuit_leaves_the_circuit_alone():
    assert _easee({"e1": 100, "e2": 100})._shared_circuit("car") is True
    assert _easee({"e1": 100, "e2": 200})._shared_circuit("car") is False  # another circuit: as before
    calls = adapters.charger_calls("charge", [], "easee", 16, "dev", shared_circuit=True)
    assert [c["service"] for c in calls] == ["set_charger_dynamic_limit", "action_command"]


def test_ohme_evcc_and_zappi_are_full_power_or_nothing():
    for plat in ("ohme", "evcc_intg", "myenergi"):
        c = C.Controller.__new__(C.Controller)
        c.platforms = {"car": plat}
        c.entities = {"car": ["select.x_charge_mode"]}
        assert c.onoff("car") is True, plat
    c.platforms = {"car": "easee"}
    assert c.onoff("car") is False


def test_easee_unknown_circuits_are_never_the_same():
    c = _easee({"e1": "", "e2": ""})
    assert c._shared_circuit("car") is False


def test_another_cars_control_is_never_taken():
    devices = {"cp": {"via_device_id": None}, "c1": {"via_device_id": "cp"}}
    ents = [_e("number.cp_maximum_current", "cp", "ocpp"), _e("switch.cp_connector_1_charge_control", "c1", "ocpp")]
    c = C.Controller.__new__(C.Controller)
    c.ov = SimpleNamespace(settings={})
    c._devices = devices
    c.platforms = {"car": "ocpp"}
    c.car_device = "cp"
    c.car_devices = {}
    c.entities = {"car": ["number.cp_maximum_current"], "car2": ["switch.cp_connector_1_charge_control"], "battery": []}
    c._charger_relatives(ents)
    assert c.entities["car"] == ["number.cp_maximum_current"]
