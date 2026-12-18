""""Stop" while the car charges by plan (#241): no plan for it until it is unplugged, then the plan again."""

import asyncio
from types import SimpleNamespace

from energy_pilot.engine import Engine
from energy_pilot.evsoc import end_charge_now


def _ov(settings, states):
    async def call(domain, service, data):
        pass

    ov = SimpleNamespace(settings=settings, role=lambda r: {"ev_plug": "binary_sensor.plug"}.get(r), save=settings.update)
    return ov, SimpleNamespace(states=states, call_service=call)


def test_stop_ends_when_unplugged():
    st = {"ev_pause": True}
    ov, ha = _ov(st, {"binary_sensor.plug": {"state": "off"}})
    asyncio.run(end_charge_now(ov, ha, True, {}))
    assert st["ev_pause"] is False


def test_stop_stays_while_plugged_in():
    st = {"ev_pause": True}
    ov, ha = _ov(st, {"binary_sensor.plug": {"state": "on"}})
    asyncio.run(end_charge_now(ov, ha, True, {}))
    assert st["ev_pause"] is True


def test_no_car_plan_while_stopped_unless_charge_now():
    def eng(ev):
        return SimpleNamespace(ov=SimpleNamespace(ev=lambda: ev, settings={}), supplier_car=lambda: False)

    assert Engine._car(eng({"paused": True, "manual": False}), [], None, {"plug": True}, set()) is None
