"""#321: an Emaldo (Power Core) through wertigpar's "Emaldo Battery" - steered by 15-minute slot overrides over the
lease's window, the AI's plan as normal; and a template switch "Emaldo bilopladning" is offered for the car."""

import re

from energy_pilot import adapters, chargers

P = adapters.PROFILES["emaldo"]


def test_found_by_its_integration():
    ents = ["sensor.barsebaek52_batteriniveau", "sensor.barsebaek52_neteffekt"]
    assert adapters.guess_profile(ents, {"emaldo"}) == "emaldo"


def test_charge_hold_and_normal_only_for_the_lease():
    ctx = {"lease_from": "01:15", "lease_to": "03:30"}
    ch = adapters.resolve(P["charge"], [], ctx)
    assert ch[0]["service"] == "reset_to_internal" and ch[0]["data"] == {"all": True}
    assert ch[1]["data"] == {"start_time": "01:15", "end_time": "03:30", "action": "charge-100"}
    assert adapters.resolve(P["hold"], [], ctx)[1]["data"]["action"] == "idle"
    # #352: normal covers the house ("discharge-low": the sun still charges it) - not the AI's plan, which kept the power
    normal = adapters.resolve(P["normal"], [], ctx)
    assert [c["service"] for c in normal] == ["reset_to_internal", "set_slot_range"]
    assert normal[1]["data"] == {"start_time": "01:15", "end_time": "03:30", "action": "discharge-low"}
    assert "export" not in P  # its discharge covers the house only


def test_a_danish_charging_switch_is_offered():
    assert chargers.CHARGE_WORDS.search("emaldo_bilopladning")
    assert not chargers.NOT_CHARGER.search("emaldo_bilopladning emaldo_bilopladning")
    reg = [{"entity_id": "switch.emaldo_bilopladning", "device_id": None}]
    st = {"switch.emaldo_bilopladning": {"state": "off", "attributes": {"friendly_name": "Emaldo bilopladning"}}}
    assert [o["entity_id"] for o in chargers.switch_options(reg, {}, st, [], set())] == ["switch.emaldo_bilopladning"]


def test_letting_go_gives_it_back_to_the_ai_at_once():
    """#352: switched to shadow, every override cleared - not "discharge-low" running on for the rest of the lease."""
    import asyncio

    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    sent = []
    c.profile_key = lambda part: "emaldo"
    c._pool = lambda part: []
    c.intents = lambda letting_go=False: {"battery": {"intent": "normal", "ctx": {"lease_from": "14:00", "lease_to": "15:15"}}}
    c._with_owner = lambda part, calls: calls
    c._restore = lambda part, intent: []
    c._leaving_parts = lambda: set()
    c.is_battery = lambda part: True
    c.axle_hold = lambda part: False

    class Lock:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    c._lock = lambda: Lock()

    async def send(part, calls, owner):
        sent.extend(calls)

    c._hand_back_send = send
    c.__dict__["_owner_calls"] = None
    asyncio.run(c._hand_back_now("battery"))
    assert [(x["service"], x["data"]) for x in sent] == [("reset_to_internal", {"all": True})]
