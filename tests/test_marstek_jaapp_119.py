"""#119: Marstek Venus through jaapp's local API integration - its own service domain and the Auto mode button."""
from energy_pilot.adapters import PROFILES, guess_profile, resolve

ENTS = ["button.marstek_vnse3_auto_mode", "button.marstek_vnse3_ai_mode", "button.marstek_vnse3_manual_mode",
        "sensor.marstek_vnse3_battery_soc"]
CTX = {"device_id": "dev1", "power_w": 2000, "soc": 50, "min_soc": 12, "target": 90}


def test_found_by_its_integration():
    assert guess_profile(ENTS, {"marstek_local_api"}) == "marstek_local_api"


def test_calls():
    p = PROFILES["marstek_local_api"]
    ch = resolve(p["charge"], ENTS, CTX)[0]
    assert (ch["domain"], ch["service"], ch["data"]["power"]) == ("marstek_local_api", "set_passive_mode", -2000)
    n = resolve(p["normal"], ENTS, CTX)
    assert [c["data"]["entity_id"] for c in n] == ["button.marstek_vnse3_auto_mode"]
