"""#423: Peblar's "limit source" (an enum naming "charging_cable") was taken as the plug - the garage said no car.
Its "State" (no_ev_connected, charging, suspended …) is the plug; the limit source never is, also when it was chosen."""

from energy_pilot.chargers import is_plugged
from energy_pilot.detect import charger_devices, fits_role

LIMIT = ["charging_cable", "current_limiter", "dynamic_load_balancing", "external_power_limit", "group_load_balancing",
         "hardware_limitation", "high_temperature", "household_power_limit", "installer_limitation", "local_modbus_api",
         "local_rest_api", "local_scheduled_charging", "ocpp_smart_charging", "overcurrent_protection", "phase_imbalance",
         "power_factor", "solar_charging"]
STATE = ["charging", "error", "fault", "invalid", "no_ev_connected", "suspended"]
STATES = {"sensor.peblar_ev_charger_power": {"state": "0", "attributes": {"unit_of_measurement": "W", "device_class": "power"}},
          "sensor.peblar_ev_charger_limit_source": {"state": "local_rest_api", "attributes": {"device_class": "enum", "options": LIMIT}},
          "sensor.peblar_ev_charger_state": {"state": "suspended", "attributes": {"device_class": "enum", "options": STATE}},
          "sensor.peblar_ev_charger_session_energy": {"state": "0.0", "attributes": {"unit_of_measurement": "kWh"}}}


def test_the_state_is_the_plug_not_the_limit_source():
    ents = [{"entity_id": e, "platform": "peblar", "device_id": "dev1"} for e in STATES]
    got = charger_devices(ents, {"dev1": {"name": "Peblar"}}, STATES)
    assert got[0]["roles"]["ev_plug"] == "sensor.peblar_ev_charger_state"
    assert is_plugged("suspended") and not is_plugged("no_ev_connected")


def test_a_chosen_limit_source_is_no_plug():
    a = STATES["sensor.peblar_ev_charger_limit_source"]["attributes"]
    assert not fits_role("ev_plug", "sensor.peblar_ev_charger_limit_source", a, "peblar")
    assert fits_role("ev_plug", "sensor.peblar_ev_charger_state", STATES["sensor.peblar_ev_charger_state"]["attributes"], "peblar")
