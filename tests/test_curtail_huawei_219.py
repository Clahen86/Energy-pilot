"""#219: Huawei Solar has no export-limit entity - its active power control is a service on the inverter's device."""
import asyncio
from types import SimpleNamespace

from energy_pilot import curtail as C

REG = [{"entity_id": "sensor.inverter_input_power", "platform": "huawei_solar", "device_id": "inv1"},
       {"entity_id": "sensor.power_meter_active_power", "platform": "huawei_solar", "device_id": "meter"},
       {"entity_id": "sensor.batteries_charge_discharge_power", "platform": "huawei_solar", "device_id": "bat"}]


class HA:
    def __init__(self):
        self.states, self.calls = {}, []

    async def call_service(self, d, s, data):
        self.calls.append((d, s, data))


def test_found_on_the_inverter_device():
    assert C.huawei_inverter(REG) == "inv1"
    assert C.huawei_inverter([]) is None


def test_suggested_and_set_through_the_service():
    ha = HA()
    ov = SimpleNamespace(settings={"curtail": {"on": True}}, save=lambda ch: ov.settings.update(ch))
    ctl = SimpleNamespace(registry=REG, profile_key=lambda part="battery": "huawei_solar", mode=lambda p: "control")
    cu = C.Curtail(ha, ov, ctl)
    sg = cu.suggest()
    assert sg["entity"] == "huawei_solar:inv1" and sg["value"] == "zero"
    ov.settings["curtail"] = {"on": True, **sg}
    assert cu.target() == "zero" and cu._fit("huawei_solar:inv1", "zero") == ("zero", True)
    assert asyncio.run(cu._set("huawei_solar:inv1", "zero"))
    assert ha.calls[-1] == ("huawei_solar", "set_zero_power_grid_connection", {"device_id": "inv1"})
    assert cu._shows("huawei_solar:inv1", "zero")
    asyncio.run(cu._set("huawei_solar:inv1", "reset"))
    assert ha.calls[-1][1] == "reset_maximum_feed_grid_power"
    assert any(c["entity_id"] == "huawei_solar:inv1" for c in cu.status()["candidates"])


def test_inverter_named_in_another_language():
    """#275: Dutch entity names - "sensor.omvormer_ingangsvermogen" - found by the integration's own key."""
    reg = [{"entity_id": "sensor.batterijen_laad_ontlaad_vermogen", "platform": "huawei_solar", "device_id": "bat",
            "translation_key": "charge_discharge_power", "unique_id": "HV1_storage_charge_discharge_power"},
           {"entity_id": "sensor.omvormer_ingangsvermogen", "platform": "huawei_solar", "device_id": "inv",
            "translation_key": "input_power", "unique_id": "HV1_input_power"}]
    assert C.huawei_inverter(reg) == "inv"
