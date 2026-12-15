"""#214: a locked SolaX Gen3 ignored every setting - the profile unlocks it first in each step."""
from energy_pilot.adapters import PROFILES


def test_unlocked_first_in_every_step():
    p = PROFILES["solax_modbus_gen3"]
    for step in ("normal", "hold", "charge", "export"):
        assert p[step][0] == (r"select\..*lock_state$", "select", "Unlocked - Advanced")
    assert r"select\..*lock_state$" in p["optional"]


def test_the_test_unlocks_first_and_never_puts_locked_back_173():
    from energy_pilot import selftest as S
    saved = {"select.solax_inverter_lock_state": "Locked",
             "select.solax_inverter_charger_use_mode": "Force Time Use",
             "time.solax_inverter_charge_start_1": "02:00:00"}
    calls = S.SelfTest._restore_calls(saved)
    assert calls[0]["data"] == {"entity_id": "select.solax_inverter_lock_state", "option": "Unlocked - Advanced"}
    assert not any(c["data"].get("option") == "Locked" for c in calls)
    assert {c["data"]["entity_id"] for c in calls[1:]} == {"select.solax_inverter_charger_use_mode", "time.solax_inverter_charge_start_1"}
