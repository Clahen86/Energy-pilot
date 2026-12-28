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


def test_power_steady_in_its_block_399():
    """#399: each new power cleared and rewrote the schedule - the battery discharged in the gap. In one block the
    calm ramp's small steps keep the power sent; a big change or a new block is written."""
    c = _ctl(True)
    w = lambda pw, h=2: (lambda x: (c._sp_steady(x), x["power_w"])[1])({"sp_day": "Mon", "sp_h": h, "power_w": pw})  # noqa: E731
    assert w(1200) == 1200
    assert w(1400) == 1200 and w(1000) == 1200, "200 W steps: the schedule isn't written again"
    assert w(2400) == 2400, "a big change is sent"
    assert w(1400, h=4) == 1400, "a new block takes the power now"
