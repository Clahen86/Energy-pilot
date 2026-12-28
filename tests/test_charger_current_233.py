"""#233: the charger's current picked by hand (an Alfen whose current isn't found by its name) - saved, used instead
of the guessed one (a number or a list), never "on/off only", forgotten when it is gone, and with a known integration
it takes the place of the integration's own current number while its other steps stay."""

import asyncio

from energy_pilot import adapters, chargers
from energy_pilot.control import Controller

from test_huawei_device_225 import HA
from test_powerwall_teslemetry import OV

SW = "switch.alfen_charger_enabled"
AMPS = "number.alfen_modbus_max_amps"
SEL = "select.alfen_modbus_amp_steps"
REG = [{"entity_id": "sensor.alfen_power", "platform": "modbus", "device_id": "alfen"},
       {"entity_id": SW, "platform": "modbus", "device_id": "alfen"},
       {"entity_id": AMPS, "platform": "modbus", "device_id": "alfen"},
       {"entity_id": SEL, "platform": "modbus", "device_id": "alfen"},
       {"entity_id": "number.inverter_battery_limit", "platform": "solarman", "device_id": "inv"}]


class OV2(OV):
    def save(self, upd, *_a):
        self.settings.update(upd)


def ctl(settings=None, reg=REG):
    states = {e["entity_id"]: {"state": "6", "attributes": {}} for e in reg}
    states[SW] = {"state": "off", "attributes": {"friendly_name": "alfen Charger enabled"}}
    states[AMPS]["attributes"] = {"unit_of_measurement": "A", "min": 6, "friendly_name": "Max amps"}
    states[SEL] = {"state": "10A", "attributes": {"options": ["6A", "10A", "16A"], "friendly_name": "Amp steps"}}
    c = Controller(HA(states, reg), OV2({"ev_power": "sensor.alfen_power"}, {"ev_switch": SW, **(settings or {})}), None)
    asyncio.run(c.discover())
    return c


def ids(calls):
    return [(c["service"], c["data"].get("entity_id"), c["data"].get("value", c["data"].get("option"))) for c in calls]


def test_saved_as_a_setting(tmp_path):
    """ev_current really is kept (1.45.0 dropped "away": it wasn't a known setting) - and a charger's "current" too."""
    from energy_pilot.overview import Overview

    class H:
        states, config = {}, {"time_zone": "Europe/Copenhagen"}

    o = Overview(H(), tmp_path)
    o.save({"ev_current": AMPS, "chargers": [{"power": "sensor.x", "current": SEL}]}, "app")
    o2 = Overview(H(), tmp_path)
    assert o2.settings["ev_current"] == AMPS and o2.settings["chargers"][0]["current"] == SEL


def test_picked_number_is_used():
    c = ctl({"ev_current": AMPS})
    assert c.currents == {"car": AMPS} and AMPS in c.entities["car"]
    got = ids(c.calls("car", {"intent": "charge", "ctx": {"current": 13}}))
    assert ("set_value", AMPS, 13) in got and ("turn_on", SW, None) in got
    assert not any(e == SEL for _s, e, _v in got)  # only the picked one


def test_picked_list_is_used():
    c = ctl({"ev_current": SEL})
    got = ids(c.calls("car", {"intent": "charge", "ctx": {"current": 13}}))
    assert ("select_option", SEL, "10A") in got and not any(e == AMPS for _s, e, _v in got)


def test_not_on_off_only_and_its_minimum():
    c = ctl({"ev_current": AMPS})
    assert c.onoff("car") is False
    assert c.min_amps("car") == 6
    assert c.current_used("car") == AMPS


def test_found_by_itself_shown_when_nothing_picked():
    c = ctl()
    assert c.currents == {} and c.current_used("car") in (AMPS, SEL)


def test_gone_is_forgotten():
    c = ctl({"ev_current": "number.alfen_old_amps"})
    assert c.currents == {} and c.ov.settings.get("ev_current") is None


def test_disabled_is_forgotten():
    reg = [dict(e, disabled_by="user") if e["entity_id"] == AMPS else e for e in REG]
    c = ctl({"ev_current": AMPS}, reg)
    assert "car" not in c.currents and c.ov.settings.get("ev_current") is None


def test_known_integration_gets_the_picked_current():
    """An Alfen through its own integration: the picked number takes the place of its socket current - both for the
    current and for the pause at 0 A."""
    ents = ["number.alfen_power_connector_max_current_socket_1", AMPS]
    got = ids(adapters.charger_calls("charge", ents, "alfen_wallbox", 10, current_entity=AMPS))
    assert got == [("set_value", AMPS, 10)]
    got = ids(adapters.charger_calls("stop", ents, "alfen_wallbox", 10, current_entity=AMPS))
    assert got == [("set_value", AMPS, 0)]
    # nothing picked: as before
    assert ids(adapters.charger_calls("charge", ents, "alfen_wallbox", 10)) == [("set_value", ents[0], 10)]


def test_known_integration_keeps_its_other_steps():
    """OCPP: the picked current replaces "Maximum Current", "Charge Control" stays."""
    ents = ["number.cp_maximum_current", "switch.cp_charge_control", AMPS]
    got = ids(adapters.charger_calls("charge", ents, "ocpp", 16, current_entity=AMPS))
    assert ("set_value", AMPS, 16) in got and ("turn_on", "switch.cp_charge_control", None) in got
    assert not any(e == "number.cp_maximum_current" for _s, e, _v in got)


def test_options_charger_first_never_the_inverter():
    states = {e["entity_id"]: {"state": "1", "attributes": {}} for e in REG}
    states["number.inverter_battery_limit"]["attributes"] = {"unit_of_measurement": "A"}
    states["number.garage_amps"] = {"state": "1", "attributes": {"unit_of_measurement": "A", "friendly_name": "Garage amps"}}
    reg = REG + [{"entity_id": "number.garage_amps", "platform": "template", "device_id": ""}]
    opts = chargers.current_options(reg, states, {"alfen"}, {"inv"})
    got = [o["entity_id"] for o in opts]
    assert set(got[:2]) == {AMPS, SEL} and "number.garage_amps" in got and "number.inverter_battery_limit" not in got
