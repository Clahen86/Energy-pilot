"""#369: SolPlanet's "Reserve power mode" charged at 9 kW against the owner's 5 kW - the test recipe charges like selling:
one charge slot from now at "Schedule Input Power", in Custom mode. Only with the setting sp_charge_limited."""
from datetime import datetime
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot.control import Controller

SP = ["select.solplanet_battery_work_mode", "number.solplanet_battery_soc_min", "number.solplanet_battery_soc_max",
      "number.solplanet_battery_schedule_input_power", "number.solplanet_battery_schedule_output_power"]
SENSOR = "binary_sensor.ai_hb_g2_series_schedule_configured"


def test_charge_at_the_planned_power():
    ctx = {"sp_sensor": SENSOR, "power_w": 2400, "target": 97, "min_soc": 10, **adapters.alpha_windows(datetime(2026, 12, 26, 15, 30))}
    calls = adapters.resolve(adapters.PROFILES["solplanet"]["charge_limited"], SP, ctx)
    assert [c["data"].get("value") for c in calls[:2]] == [97, 10], "it stops at the target, the floor stays the owner's"
    rest = calls[2:]
    assert [c["service"] for c in rest] == ["clear_schedule", "set_value", "set_schedule_slots", "select_option"]
    assert rest[1]["data"] == {"entity_id": "number.solplanet_battery_schedule_input_power", "value": 2400}
    assert rest[2]["data"]["mode"] == "charge" and rest[2]["data"]["entity_id"] == SENSOR
    assert rest[3]["data"]["option"] == "re:custom"


def _ctl(on):
    c = Controller.__new__(Controller)
    c.ov = SimpleNamespace(settings={"sp_charge_limited": on})
    c.profile_key = lambda part="battery": "solplanet"
    c.behind_emma = lambda: False
    c._pool = lambda part="battery": SP
    return c


def test_only_when_turned_on():
    assert _ctl(False).profile_steps()["charge"] == adapters.PROFILES["solplanet"]["charge"]
    assert _ctl(True).profile_steps()["charge"] == adapters.PROFILES["solplanet"]["charge_limited"]
