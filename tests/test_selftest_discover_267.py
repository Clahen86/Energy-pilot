"""#267: a charger set up and tested at once - the test looks for its controls first instead of failing on none."""
import asyncio
from types import SimpleNamespace

from energy_pilot import selftest


def test_controls_are_looked_for_before_the_test():
    found = []

    async def discover():
        found.append(1)
        ctl.entities["car"] = ["select.zappi_charge_mode"]

    ctl = SimpleNamespace(entities={"car": []}, discover=discover, testing=set())
    me = SimpleNamespace(ctl=ctl, _extra_cars=lambda: [], _snapshot=lambda parts: (_ for _ in ()).throw(RuntimeError("stop here")))
    try:
        asyncio.run(selftest.SelfTest._run(me, ["car"]))
    except Exception:  # noqa: BLE001 - only the start of the run matters here
        pass
    assert found == [1] and ctl.entities["car"]
