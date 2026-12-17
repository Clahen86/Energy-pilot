"""#249 reports: a value the control won't take (SolaX' 6553.5) no longer keeps the settings after it from going back."""
import asyncio
from types import SimpleNamespace

from energy_pilot.selftest import SelfTest

N, S = "number.solax_inverter_max_charge_power_from_grid", "select.solax_inverter_allow_grid_charge"


def test_one_refused_value_does_not_stop_the_rest():
    t = SelfTest.__new__(SelfTest)
    saved_state, sent = {}, []

    async def send(calls, **kw):
        sent.extend(calls)
        return "failed: number.set_value" if calls[0]["data"]["entity_id"] == N else "ok"

    def clamp(calls):
        for c in calls:
            if c["data"]["entity_id"] == N:
                c["data"]["value"] = 6000
        return calls

    t.ctl = SimpleNamespace(_send=send, _clamp=clamp, _matches=lambda c: c["data"]["entity_id"] != N, bat_parts=lambda: [],
                            follow_on=lambda p: False, ha=SimpleNamespace(states={N: {"state": "3000"}, S: {"state": "Disabled"}}))
    t.ov = SimpleNamespace(settings={"selftest": {"saved": {N: "6553.5", S: "Enabled"}}})
    t._save = lambda **kw: saved_state.update(kw)
    asyncio.run(t._restore())
    assert [c["data"]["entity_id"] for c in sent] == [N, S]
    assert sent[0]["data"]["value"] == 6000  # within the control's limits
    assert [x["entity"] for x in saved_state["restored"]["left"]] == [N]
