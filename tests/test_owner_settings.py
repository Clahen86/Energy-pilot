"""The owner's own settings: written down when Energy Pilot takes over, put back when it lets go (0.126)."""

import asyncio
from types import SimpleNamespace

from energy_pilot import adapters, registers
from energy_pilot import control as C


class OV:
    def __init__(self, settings=None):
        self.settings = settings or {}

    def save(self, changes, source=None):
        self.settings.update(changes)


def _growatt(states):
    c = C.Controller.__new__(C.Controller)
    c.ov = OV({"inverter_profile": "growatt"})
    c.ha = SimpleNamespace(states=states)
    c.entities = {"battery": sorted(e for e in states if e.split(".")[0] in ("select", "number", "switch")), "car": []}
    c.platforms = {"battery": "mqtt", "car": None}
    c.model = "Growatt SPH"
    c.last = {}
    return c


OWNER = {
    "select.growatt_work_mode_priority": {"state": "Battery first"},  # the owner's own: battery first at night
    "number.growatt_load_first_stop_discharge": {"state": "20"},
    "select.growatt_battery_first_grid_charge": {"state": "Enabled"},
    "switch.growatt_battery_first_slot_1_enabled": {"state": "on"},
    "select.growatt_battery_first_slot_1_start": {"state": "02:00"},
    "select.growatt_battery_first_slot_1_end": {"state": "05:00"},
    "number.growatt_battery_first_stop_charge": {"state": "90"},
    "number.growatt_battery_first_charge_rate": {"state": "100"},
}


def test_written_down_at_takeover_and_put_back_when_letting_go():
    states = {k: dict(v) for k, v in OWNER.items()}
    c = _growatt(states)
    c.set_mode("battery", "control")
    assert c.ov.settings["owner_pending"] == ["battery"]
    asyncio.run(c._owner_snapshot("battery"))  # the first round, before anything is sent
    snap = c.ov.settings["owner_settings"]["battery"]
    assert snap["values"]["select.growatt_work_mode_priority"] == "Battery first" and c.ov.settings["owner_pending"] == []
    # Energy Pilot runs it: its own values now
    states["select.growatt_work_mode_priority"]["state"] = "Load first"
    states["switch.growatt_battery_first_slot_1_enabled"]["state"] = "off"
    states["number.growatt_load_first_stop_discharge"]["state"] = "10"
    back = c._owner_back("battery")
    by = {x["data"]["entity_id"]: x for x in back}
    assert by["select.growatt_work_mode_priority"]["data"]["option"] == "Battery first"
    assert by["switch.growatt_battery_first_slot_1_enabled"]["service"] == "turn_on"
    assert by["number.growatt_load_first_stop_discharge"]["data"]["value"] == 20.0
    # the whole programme goes back once anything differs (SolarAssistant overwrites a slot when the mode changes)
    assert by["number.growatt_battery_first_stop_charge"]["data"]["value"] == 90.0
    assert c._owner_back("battery") and not [x for x in back if x["data"].get("entity_id") is None]


def test_a_restart_never_takes_energy_pilots_own_values_for_the_owners():
    states = {k: dict(v) for k, v in OWNER.items()}
    c = _growatt(states)
    c.ov.settings["control"] = {"battery": "control"}  # controlling since before the restart, no pending
    c.set_mode("battery", "control")  # (already control: no new snapshot asked for)
    assert not c.ov.settings.get("owner_pending")
    assert c._owner_back("battery") == []


def test_hand_back_puts_them_back_after_normal_and_forgets_them_once_it_took():
    states = {k: dict(v) for k, v in OWNER.items()}
    c = _growatt(states)
    c.set_mode("battery", "control")
    asyncio.run(c._owner_snapshot("battery"))
    states["select.growatt_work_mode_priority"]["state"] = "Load first"
    sent = []

    async def send(calls, force=False, part=None):
        sent.extend(calls)
        return "ok"

    c._send = send
    c.intents = lambda **_k: {"battery": {"intent": "hold", "ctx": {"soc": 50, "min_soc": 10}}}
    c.calls = lambda part, want: [{"domain": "select", "service": "select_option",
                                   "data": {"entity_id": "select.growatt_work_mode_priority", "option": "Load first"}}]
    c._restore = lambda part, intent: []
    c.blocked = lambda part: None
    asyncio.run(c.hand_back("battery"))
    mode = [x for x in sent if x["data"].get("entity_id") == "select.growatt_work_mode_priority"]
    assert [x["data"]["option"] for x in mode] == ["Battery first"]  # the owner's own - never normal's as well
    assert "battery" not in c.ov.settings.get("owner_settings", {})


def test_registers_are_written_down_and_put_back_too():
    c = C.Controller.__new__(C.Controller)
    c.ov = OV({"inverter_profile": "sofar_me"})
    c.ha = SimpleNamespace(states={})
    c.entities = {"battery": [], "car": []}
    c.platforms = {"battery": "solarman", "car": None}
    c.service_fields = {registers.SOLARMAN_WRITE: {"device", "address", "values"}}
    c.last = {}
    raw = {0x1200: 1, 0x1201: 0x0100, 0x1202: 0x0500, 0x1203: 0, 0x1204: 0, 0x1205: 2000, 0x1206: 0}
    c.regs = {"sofar_me": {"controls": registers.MAPS["sofar_me"][0]["controls"], "raw": {}, "device": "dev1", "field": "address"}}

    async def call_service(domain, service, data, response=False):  # read at the takeover, never the old cache
        return {"response": {str(a): raw.get(a, 0) for a in range(data["address"], data["address"] + data["count"])}}

    c.ha = SimpleNamespace(states={}, call_service=call_service)
    c.set_mode("battery", "control")
    asyncio.run(c._owner_snapshot("battery"))
    back = c._owner_back("battery")
    assert back[-1] == {"domain": "solarman", "service": "write_multiple_registers", "data": {"device": "dev1", "address": 0x1200, "values": [1]}}
    assert len(back) == 7  # its mode last, after the windows and powers (the profile's own order)
    c.regs["sofar_me"]["device"] = "another"
    assert c._owner_back("battery") == []  # another inverter now: never written to it


def test_a_chargers_current_and_mode_but_never_its_start_switch():
    c = C.Controller.__new__(C.Controller)
    c.ov = OV({})
    c.ha = SimpleNamespace(states={"number.wb_maximum_charging_current": {"state": "16"}, "switch.wb_pause_resume": {"state": "on"}})
    c.entities = {"battery": [], "car": ["number.wb_maximum_charging_current", "switch.wb_pause_resume"]}
    c.platforms = {"battery": None, "car": "wallbox"}
    owned = dict(c._owned_controls("car"))
    assert owned == {"number.wb_maximum_charging_current": "number"}
    c.platforms = {"battery": None, "car": "evcc_intg"}
    c.entities["car"] = ["select.evcc_carport_mode"]
    assert c._owned_controls("car") == []  # evcc's "now" would start the car: never written back


def test_the_way_back_never_sends_normal_and_the_owners_value_for_the_same_control():
    states = {k: dict(v) for k, v in OWNER.items()}
    c = _growatt(states)
    c.set_mode("battery", "control")
    asyncio.run(c._owner_snapshot("battery"))
    states["select.growatt_work_mode_priority"]["state"] = "Load first"
    normal = [{"domain": "select", "service": "select_option", "data": {"entity_id": "select.growatt_work_mode_priority", "option": "Load first"}},
              {"domain": "switch", "service": "turn_off", "data": {"entity_id": "switch.growatt_battery_first_slot_1_enabled"}}]
    c._clamp = lambda calls: calls
    out = c._with_owner("battery", normal)
    assert not [x for x in out if x["data"]["entity_id"] == "select.growatt_work_mode_priority"]  # normal's left out
    out = out + c._owner_calls  # the owner's whole programme, sent after (forced, in order)
    mode = [x for x in out if x["data"]["entity_id"] == "select.growatt_work_mode_priority"]
    assert [x["data"]["option"] for x in mode] == ["Battery first"]
    # normal's "off" for the slot is left out - the owner's "on" goes back with the rest of the programme
    slot = [x["service"] for x in out if x["data"]["entity_id"] == "switch.growatt_battery_first_slot_1_enabled"]
    assert slot == ["turn_on"]


def test_nothing_differs_nothing_is_written():
    c = _growatt({k: dict(v) for k, v in OWNER.items()})
    c.set_mode("battery", "control")
    asyncio.run(c._owner_snapshot("battery"))
    assert c._owner_back("battery") == []


def test_pending_is_dropped_when_control_ends_before_a_first_round():
    c = _growatt({k: dict(v) for k, v in OWNER.items()})
    c.set_mode("battery", "control")
    c.set_mode("battery", "shadow")
    assert c.ov.settings["owner_pending"] == []


def test_hints_from_users_reports():
    c = _growatt({"select.sa_output_source_priority": {"state": "unavailable"}})
    assert c.hints() == ["growatt_renamed"]
    c = _growatt({"select.growatt_work_mode_priority": {"state": "Load first"}})
    assert c.hints() == []
    c.ov.settings["inverter_profile"] = "solax_modbus_rc"
    assert c.hints() == ["solax_rc_enable"]


def test_what_was_put_back_is_kept_a_week_and_said():
    """#358: a Luxpower's night charge switch was off after letting go, and nothing showed what had been put back. Now
    it's kept for a week (the report) and said once in Home Assistant."""
    said = []

    async def call_service(domain, service, data):
        said.append((domain, service, data))

    c = C.Controller.__new__(C.Controller)
    c.ov = OV({"owner_settings": {"battery": {"at": 1, "values": {"switch.lxp_ac_charging": "on", "number.lxp_ac_charge_end_soc": "100"}}},
               "owner_last": {"car": {"restored_at": 0, "values": {}}}})  # one older than a week: dropped
    c.ha = SimpleNamespace(states={"switch.lxp_ac_charging": {"attributes": {"friendly_name": "AC charge enable"}}},
                           config={"language": "en"}, call_service=call_service)
    c.profile_key = lambda part="battery": "luxpower"

    async def run():
        c._owner_done("battery")
        await asyncio.sleep(0)

    asyncio.run(run())
    assert "battery" not in c.ov.settings["owner_settings"]
    last = c.ov.settings["owner_last"]
    assert list(last) == ["battery"] and last["battery"]["values"]["switch.lxp_ac_charging"] == "on"
    assert said and said[0][:2] == ("persistent_notification", "create")
    assert "AC charge enable: on" in said[0][2]["message"]
