"""#416: a Zaptec that needs authorising: "Authorize charging" is pressed before Resume - and when the charger
refuses it (authorisation off, or already done), the rest of the charge still goes."""

import asyncio

import test_growatt_refused_282 as g
from energy_pilot import adapters

Z = ["number.zaptec_installation_available_current", "button.zaptec_go_authorize_charging",
     "button.zaptec_go_resume_charging", "button.zaptec_go_stop_charging"]


def test_authorize_before_resume():
    c = adapters.charger_calls("charge", Z, "zaptec", 10)
    assert [x["data"]["entity_id"] for x in c] == [Z[0], Z[1], Z[2]]
    # without the button (older integration): as before
    assert [x["data"]["entity_id"] for x in adapters.charger_calls("charge", [Z[0], Z[2], Z[3]], "zaptec", 10)] == [Z[0], Z[2]]


def test_a_refused_authorize_is_let_go(monkeypatch):
    async def nap(_s):
        return None
    monkeypatch.setattr("energy_pilot.control.asyncio.sleep", nap)

    class HA4(g.HA3):
        async def call_service(self, domain, service, data):
            if data.get("entity_id") == Z[1]:
                raise RuntimeError("Charger is not waiting for authorization")
            self.sent.append(data.get("entity_id"))

    g_HA3 = g.HA3
    g.HA3 = HA4
    try:
        c = g.ctl()
    finally:
        g.HA3 = g_HA3
    asyncio.run(c._send(adapters.charger_calls("charge", Z, "zaptec", 10), force=True))
    assert Z[0] in c.ha.sent and Z[2] in c.ha.sent
    assert not c.last_send_error and "refused_steps" not in c.ov.settings


def test_found_in_any_language_by_its_key():
    """Zaptec's key is "authorize_charge" (the Swedish id is button.carport_auktorisera_laddning)."""
    sv = ["number.hus_tillganglig_strom", "button.carport_auktorisera_laddning", "button.carport_ateruppta_laddning"]
    adapters.ALIASES = {sv[0]: "number.tk_available_current", sv[1]: "button.tk_authorize_charge", sv[2]: "button.tk_resume_charging"}
    try:
        c = adapters.charger_calls("charge", sv, "zaptec", 10)
        assert [x["data"]["entity_id"] for x in c] == sv
        assert adapters.soft_press(c[1]) and not adapters.soft_press(c[2])
    finally:
        adapters.ALIASES = {}
