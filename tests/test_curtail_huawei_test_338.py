"""#338: the stop-selling test left a Huawei at 0 W to the grid - its power control is a service with no state, so
nothing was kept to put back. The test now puts it back with "reset", and what an older test left is mended."""
import asyncio
from types import SimpleNamespace

from energy_pilot import curtail as C

REG = [{"entity_id": "sensor.inverter_input_power", "platform": "huawei_solar", "device_id": "inv1"}]
E_ = "huawei_solar:inv1"


class HA:
    def __init__(self):
        self.states, self.calls = {}, []

    async def call_service(self, d, s, data):
        self.calls.append((d, s, data))


def _cu(settings, grid):
    ha = HA()
    ov = SimpleNamespace(settings=settings, save=lambda ch: ov.settings.update(ch), flow=lambda: {"grid": grid[0]})
    ctl = SimpleNamespace(registry=REG, profile_key=lambda part="battery": "huawei_solar", mode=lambda p: "control", testing=set(), last={})
    return C.Curtail(ha, ov, ctl), ha, ov


def test_the_test_puts_the_inverter_back(monkeypatch):
    grid = [-552]
    cu, ha, ov = _cu({"curtail": {"on": True, "entity": E_, "value": "zero"}}, grid)

    async def fast(_s):
        grid[0] = 11  # the export stopped

    monkeypatch.setattr(asyncio, "sleep", fast)
    res = asyncio.run(cu.test())
    assert res["result"] == "ok" and res["saved"] == {E_: "reset"}
    assert [c[1] for c in ha.calls] == ["set_zero_power_grid_connection", "reset_maximum_feed_grid_power"]
    assert not ov.settings.get("curtail_saved")


def test_what_an_older_test_left_is_put_back():
    s = {"curtail": {"on": True, "entity": E_, "value": "zero", "below": 0}, "curtail_saved": None,
         "curtail_test": {"result": "ok", "saved": {E_: None}}}
    cu, ha, ov = _cu(s, [100])
    cu.sell_now = lambda: 0.08  # selling pays: no stop wanted
    asyncio.run(cu.tick())
    assert ("huawei_solar", "reset_maximum_feed_grid_power", {"device_id": "inv1"}) in ha.calls
    assert not ov.settings.get("curtail_saved") and ov.settings["curtail_test"]["saved"] == {E_: "reset"}
    n = len(ha.calls)
    asyncio.run(cu.tick())  # once only
    assert len(ha.calls) == n
