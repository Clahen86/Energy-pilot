"""Lessons from evcc's templates: Sigenergy MQTT normal restores its limits, SolarEdge hold its charge limit,
go-e over MQTT never writes the load balancer's lot_amp, Easee starts at 7 A at the least."""
from types import SimpleNamespace

from energy_pilot import adapters, control as C
from energy_pilot.adapters import PROFILES, resolve

CTX = {"max_power_kw": 5, "max_charge_kw": 5, "max_charge_w": 5000, "power_w": 2000, "soc": 50, "min_soc": 10}


def test_sigen_mqtt_normal_restores_limits():
    key = next(k for k, p in PROFILES.items() if any("_plant_remote_ems_control_mode" in s[0] for s in p.get("normal", [])))
    ents = ["switch.sig_plant_remote_ems", "select.sig_plant_remote_ems_control_mode",
            "number.sig_plant_max_discharging_limit", "number.sig_plant_max_charging_limit"]
    vals = {c["data"]["entity_id"]: c["data"].get("value") for c in resolve(PROFILES[key]["normal"], ents, CTX)}
    assert vals["number.sig_plant_max_discharging_limit"] == 5


def test_solaredge_hold_restores_charge_limit():
    ents = ["select.se_storage_control_mode", "select.se_storage_default_mode", "select.se_storage_command_mode",
            "number.se_storage_discharge_limit", "number.se_storage_charge_limit"]
    vals = {c["data"]["entity_id"]: c["data"].get("value") for c in resolve(PROFILES["solaredge_modbus_multi"]["hold"], ents, CTX)}
    assert vals["number.se_storage_charge_limit"] == 5000 and vals["number.se_storage_discharge_limit"] == 0


def test_goe_mqtt_not_lot_amp():
    pat = adapters.CHARGER_SERVICES["goecharger_mqtt"]["charge"][0][0]
    assert adapters.hit(pat, "number.goe_123_amp") and not adapters.hit(pat, "number.goe_123_lot_amp")


def test_easee_min_7():
    c = C.Controller.__new__(C.Controller)
    c.entities, c.platforms = {"car": []}, {"car": "easee"}
    c.ha = SimpleNamespace(states={})
    c.ov = SimpleNamespace(settings={})
    assert c.min_amps("car") == 7
