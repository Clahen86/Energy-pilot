"""#119: a Marstek on jaapp's Local API without a Marstek meter idles in Auto - "Energy Pilot covers the house" runs it
in passive mode with the power Energy Pilot works out."""

from energy_pilot import adapters


def test_local_api_can_follow_the_house():
    prof = adapters.PROFILES["marstek_local_api"]
    assert prof.get("follow_start") and prof.get("follow_call")
    calls = adapters.resolve(prof["follow_call"], [], {"power_w": 1234, "device_id": "dev9"})
    assert calls == [{"domain": "marstek_local_api", "service": "set_passive_mode",
                      "data": {"device_id": "dev9", "power": 1234, "duration": 900}}]
