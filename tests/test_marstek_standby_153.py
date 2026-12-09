"""#153: a Marstek whose stop is called "standby" is stopped by hold and normal (and hold sets 0 W first)."""
import re

from energy_pilot import adapters

ENTS = ["switch.ve1_rs485_bedrijfsmodus", "number.ve1_forceer_ontlaadvermogen", "select.ve1_geforceerde_modus"]
ALIAS = {"switch.ve1_rs485_bedrijfsmodus": "switch.tk_rs485_control_mode",
         "number.ve1_forceer_ontlaadvermogen": "number.tk_set_discharge_power",
         "select.ve1_geforceerde_modus": "select.tk_force_mode"}


def test_standby_is_the_stop(monkeypatch):
    monkeypatch.setattr(adapters, "ALIASES", ALIAS)
    prof = adapters.PROFILES["marstek_venus"]
    for step in ("hold", "normal"):
        calls = adapters.resolve(prof[step], ENTS, {})
        opt = next(c["data"]["option"] for c in calls if c["service"] == "select_option")
        assert adapters.pick_option(opt[3:], ["standby", "charge", "discharge"]) == "standby"
    hold = adapters.resolve(prof["hold"], ENTS, {})
    assert {"domain": "number", "service": "set_value", "data": {"entity_id": "number.ve1_forceer_ontlaadvermogen", "value": 0}} in hold
    assert adapters.pick_option("^(none|stop|standby)$", ["None", "Charge", "Discharge"]) == "None"
