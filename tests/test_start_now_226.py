"""#226: "Start now" on a machine - started at once, whatever the price; back to planning by price after the run."""
import asyncio
from datetime import timedelta

from energy_pilot.engine import Hour
from energy_pilot.things import Things
from test_things import T0, FakeHA, hours

ST = {"things": [{"id": "d", "kind": "machine", "start": "button.d_start", "power": "sensor.d", "mode": "cheap", "kwh": 1.0, "kw": 1.0}]}


def test_start_now_replaces_the_planned_time_and_presses_at_once():
    th = Things({})
    hs = hours([2.0] * 24)
    hs[5] = Hour(hs[5].start, 0.2, 0.05, 0.5, 0)
    th.arm("d", True)
    assert th.plan(ST, hs, T0, {}, {}, None)[0]["start"] == hs[5].start.isoformat()  # Ready: the cheap hour
    th.start_now("d")
    assert th.plan(ST, hs, T0, {}, {}, None)[0]["start"] == T0.isoformat()  # now - and counted in the plan from now
    ha = FakeHA({"button.d_start": {"state": "unknown"}, "sensor.d": {"state": "0"}})
    asyncio.run(th.tick(ha, ST, T0, 2.0, 0.05, 100))
    assert ("button", "press", {"entity_id": "button.d_start"}) in ha.calls
    for i in range(1, 200):  # runs an hour, then rests: done
        ha.states["sensor.d"]["state"] = "1500" if i < 120 else "0"
        asyncio.run(th.tick(ha, ST, T0 + timedelta(seconds=30 * i), 2.0, 0.05, 100))
    s = th.st("d")
    assert not s["armed"] and not s.get("go_now")  # the next run is planned by price again
    th.arm("d", True)
    assert th.plan(ST, hs, T0, {}, {}, None)[0]["start"] == hs[5].start.isoformat()


def test_start_now_presses_in_shadow_too_and_cancel_clears_it():
    th = Things({})
    th.start_now("d")
    ha = FakeHA({"button.d_start": {"state": "unknown"}, "sensor.d": {"state": "0"}})
    asyncio.run(th._tick_machine(ha, ST["things"][0], T0, 2.0, 0.05, 100, 30, act=False))
    assert ("button", "press", {"entity_id": "button.d_start"}) in ha.calls  # a person's choice: also in shadow
    th2 = Things({})
    th2.start_now("d")
    th2.arm("d", False)
    assert not th2.st("d").get("go_now") and not th2.st("d")["armed"]
