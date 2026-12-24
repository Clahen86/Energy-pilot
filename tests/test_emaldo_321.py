"""#321: an Emaldo (Power Core) through wertigpar's "Emaldo Battery" - steered by 15-minute slot overrides over the
lease's window, the AI's plan as normal; and a template switch "Emaldo bilopladning" is offered for the car."""

import re

from energy_pilot import adapters, chargers

P = adapters.PROFILES["emaldo"]


def test_found_by_its_integration():
    ents = ["sensor.barsebaek52_batteriniveau", "sensor.barsebaek52_neteffekt"]
    assert adapters.guess_profile(ents, {"emaldo"}) == "emaldo"


def test_charge_and_hold_only_for_the_lease_and_normal_back_to_the_ai():
    ctx = {"lease_from": "01:15", "lease_to": "03:30"}
    ch = adapters.resolve(P["charge"], [], ctx)
    assert ch[0]["service"] == "reset_to_internal" and ch[0]["data"] == {"all": True}
    assert ch[1]["data"] == {"start_time": "01:15", "end_time": "03:30", "action": "charge-100"}
    assert adapters.resolve(P["hold"], [], ctx)[1]["data"]["action"] == "idle"
    assert [c["service"] for c in adapters.resolve(P["normal"], [], ctx)] == ["reset_to_internal"]
    assert "export" not in P  # its discharge covers the house only


def test_a_danish_charging_switch_is_offered():
    assert chargers.CHARGE_WORDS.search("emaldo_bilopladning")
    assert not chargers.NOT_CHARGER.search("emaldo_bilopladning emaldo_bilopladning")
    reg = [{"entity_id": "switch.emaldo_bilopladning", "device_id": None}]
    st = {"switch.emaldo_bilopladning": {"state": "off", "attributes": {"friendly_name": "Emaldo bilopladning"}}}
    assert [o["entity_id"] for o in chargers.switch_options(reg, {}, st, [], set())] == ["switch.emaldo_bilopladning"]
