"""Deye (#190): a lost link never makes the owner's Solar Sell be forgotten, and the battery's selling power no
longer caps the sun's surplus."""

import asyncio
from types import SimpleNamespace

from energy_pilot import adapters, control as C
from energy_pilot.curtail import PUT_BACK_TRIES, Curtail
from test_curtail import HA, Ov


class _OfflineHA(HA):
    down = False

    async def call_service(self, dom, svc, data):
        if self.down:
            raise ConnectionError("disconnected")
        await super().call_service(dom, svc, data)


def test_owner_value_kept_through_many_failures_and_put_back():
    ha, sell = _OfflineHA(), [-0.1]
    ov = Ov(ha, sell)
    c = Curtail(ha, ov, SimpleNamespace(mode=lambda p: "control"))
    asyncio.run(c.tick())
    assert ha.states["number.growatt_export_limit"]["state"] == "0"
    sell[0], ha.down = 0.3, True
    for _ in range(PUT_BACK_TRIES * 2):  # writes refused
        asyncio.run(c.tick())
    ha.states["number.growatt_export_limit"]["state"] = "unavailable"
    for _ in range(PUT_BACK_TRIES * 2):  # offline
        asyncio.run(c.tick())
    assert ov.settings["curtail_saved"] == {"number.growatt_export_limit": "100"}
    ha.down = False
    ha.states["number.growatt_export_limit"]["state"] = "0"
    asyncio.run(c.tick())
    assert ha.states["number.growatt_export_limit"]["state"] == "100" and ov.settings["curtail_saved"] is None


def _pool():
    ents = ["select.deye_time_of_use", "select.deye_work_mode", "number.deye_export_surplus_power"]
    ents += [f"number.deye_program_{n}_{k}" for n in range(1, 7) for k in ("soc", "power")]
    return ents + [f"select.deye_program_{n}_charging" for n in range(1, 7)]


def test_deye_export_sets_battery_power_in_programmes_and_opens_the_export():
    ctx = {"target": 40, "power_w": 3000, "sell_cap_w": 15000, "grid_charge": False}
    calls = adapters.resolve(adapters.PROFILES["solarman"]["export"], _pool(), ctx)
    vals = {c["data"]["entity_id"]: c["data"].get("value", c["data"].get("option")) for c in calls}
    assert vals["number.deye_export_surplus_power"] == 15000
    assert all(vals[f"number.deye_program_{n}_power"] == 3000 for n in range(1, 7))
    assert vals["select.deye_work_mode"] == "Export First"


def test_deye_programme_powers_are_put_back():
    states = {e: {"state": "5000"} for e in _pool() if e.endswith("_power")}
    states["select.deye_work_mode"] = {"state": "Zero Export To CT"}
    c = C.Controller.__new__(C.Controller)
    store = {}
    c.ha = SimpleNamespace(states=states)
    c.ov = SimpleNamespace(settings=store, save=lambda d: store.update(d))
    c.profile_key = lambda *a: "solarman"
    c._pool = lambda *a: list(states)
    c._restore("battery", "export")
    assert all(store["restore_values"][f"number.deye_program_{n}_power"] == "5000" for n in range(1, 7))
