"""#239: newer Sigenergy names - "Plant Max Charging Limit" without "ess_" - are found; a control gone for a moment
is waited for before the self-test sends."""
import asyncio
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot.control import Controller

ENTS = ["switch.sigen_0_plant_remote_ems", "select.sigen_0_plant_remote_ems_control_mode",
        "number.sigen_0_plant_max_charging_limit", "number.sigen_0_plant_max_discharging_limit",
        "number.sigen_0_plant_ess_charge_cut_off_soc", "number.sigen_0_plant_pcs_max_export_limit"]


def test_hold_sets_discharge_to_zero_on_plant_named_limits():
    v = {c["data"]["entity_id"]: c["data"].get("value") for c in adapters.resolve(adapters.PROFILES["sigen"]["hold"], ENTS, {"max_charge_kw": 5})}
    assert float(v["number.sigen_0_plant_max_discharging_limit"]) == 0
    assert "number.sigen_0_plant_pcs_max_export_limit" not in v and "number.sigen_0_plant_ess_charge_cut_off_soc" not in v


def test_waits_for_a_control_that_comes_back():
    states = {"switch.sigen_0_plant_remote_ems": {"state": "unavailable"}}
    ctl = SimpleNamespace(ha=SimpleNamespace(states=states), UNLOCK_WAIT_S=10)
    calls = [{"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.sigen_0_plant_remote_ems"}}]

    async def run():
        async def back():
            await asyncio.sleep(0.1)
            states["switch.sigen_0_plant_remote_ems"] = {"state": "on"}
        t = asyncio.create_task(back())
        await asyncio.wait_for(Controller.wait_back(ctl, calls), 5)
        await t
    orig = asyncio.sleep
    asyncio.sleep = lambda s: orig(min(s, 0.05))
    try:
        asyncio.run(run())
    finally:
        asyncio.sleep = orig
    assert states["switch.sigen_0_plant_remote_ems"]["state"] == "on"
