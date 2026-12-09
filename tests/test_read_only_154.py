"""#154: a sensor picked where a switch belongs is never switched, and the check says so."""
import asyncio
from types import SimpleNamespace

from energy_pilot import checks
from energy_pilot.engine import Battery
from energy_pilot.ha import HomeAssistant as HA


def test_binary_sensor_never_switched():
    ha = HA.__new__(HA)
    sent = []

    async def command(msg, timeout=60):
        sent.append(msg)

    ha.command = command
    assert asyncio.run(ha.call_service("binary_sensor", "turn_off", {"entity_id": "binary_sensor.gen"})) is None
    asyncio.run(ha.call_service("switch", "turn_off", {"entity_id": "switch.gen"}))
    assert [m["domain"] for m in sent] == ["switch"]


def test_check_names_the_sensor():
    roles = {"generator_switch": "binary_sensor.gen_running", "ev_manual": "input_boolean.ok"}
    st = {"chargers": [{"switch": "sensor.box_status"}]}
    ov = SimpleNamespace(settings=st, flow=lambda: {"soc": 50}, role=lambda r: roles.get(r))
    eng = SimpleNamespace(ov=ov, batt_learn=SimpleNamespace(capacity=lambda: None), ev_detected=None,
                          grid_peak=SimpleNamespace(kw=lambda: None))
    found = [c for c in checks.run(eng, [], Battery(), None, 0.0) if c["key"] == "read_only"]
    assert len(found) == 2
