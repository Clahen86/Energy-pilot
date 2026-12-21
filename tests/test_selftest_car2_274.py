"""#274: the self-test tests charger 2 too, its results under its car's name."""
import asyncio

from energy_pilot.selftest import SelfTest
from test_selftest_offline import Ctl, Ov


def _t(plug=True):
    ctl, ov = Ctl({}), Ov()
    ctl.car_parts = lambda: ["car2"]
    ctl.platforms = {}
    sent = []
    ctl.calls = lambda part, want: sent.append((part, want["intent"])) or [{"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.leaf"}}]
    ov.flow = lambda: {"cars": [{"plug": plug, "power": 3600}]}
    t = SelfTest(ctl, ov)
    out = []
    t._result = lambda *a, **k: out.append((a, k))
    t._save = lambda **k: None
    return t, out, sent


def test_charger_2_is_started_turned_down_and_stopped():
    t, out, sent = _t()

    async def step(part, step, calls, check, wait_s, base):
        out.append(((part, step, "ok"), {}))
    t._step = step
    asyncio.run(t._car_more(0, "car2"))
    assert [s for s in sent] == [("car2", "charge"), ("car2", "charge"), ("car2", "stop")]
    assert [a[1] for a, _ in out] == ["start", "low", "stop"] and all(a[0] == "car2" for a, _ in out)


def test_an_empty_charger_2_is_skipped():
    t, out, sent = _t(plug=False)
    asyncio.run(t._car_more(0, "car2"))
    assert not sent and {k["why"] for _, k in out} == {"not_plugged"}
