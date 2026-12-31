"""#240: Solis through SolisCloud (the "solis" integration's controls) has its own profile - the Solis Modbus profile
found none of its controls there ("no controls" on every self-test step)."""
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot import control as C

P = "solis_inverter_0000"
ENTS = ([f"button.{P}_solis_update_timed_charge_discharge", f"number.{P}_solis_backup_soc",
         f"number.{P}_solis_force_charge_soc", f"number.{P}_solis_overdischarge_soc",
         f"select.{P}_solis_energy_storage_control_switch", f"sensor.{P}_solis_ac_output_total_power"]
        + [f"number.{P}_solis_timed_{w}_current_{n}" for w in ("charge", "discharge") for n in (1, 2, 3)]
        + [f"time.{P}_solis_timed_{w}_{e}_{n}" for w in ("charge", "discharge") for e in ("start", "end") for n in (1, 2, 3)])
OPTS = ["Self-Use - No Grid Charging", "Timed Charge/Discharge - No Grid Charging", "Backup/Reserve - No Grid Charging",
        "Self-Use - No Timed Charge/Discharge", "Self-Use", "Off-Grid Mode", "Backup/Reserve", "Feed-in priority"]


def test_picked_by_itself():
    assert adapters.guess_profile(ENTS, {"solis"}) == "solis_cloud"


def test_every_control_found():
    p = adapters.PROFILES["solis_cloud"]
    steps = {i: p[i] for i in ("normal", "hold", "charge", "export")}
    chk = adapters.check(steps, ENTS)
    assert not any(r["missing"] for r in chk.values())


def test_modes_picked_from_the_options():
    p = adapters.PROFILES["solis_cloud"]
    mode = {s: next(v for pat, _k, v in p[s] if "energy_storage" in pat)[3:] for s in ("normal", "hold", "charge", "export")}
    assert adapters.pick_option(mode["normal"], OPTS) == "Self-Use - No Grid Charging"
    assert adapters.pick_option(mode["hold"], OPTS) == "Backup/Reserve - No Grid Charging"
    assert adapters.pick_option(mode["charge"], OPTS) == "Self-Use"
    assert adapters.pick_option(mode["export"], OPTS) == "Self-Use"


def test_slots_sent_before_the_mode():
    for step in ("charge", "export"):
        pats = [x[0] for x in adapters.PROFILES["solis_cloud"][step]]
        assert "button" in pats[-2] and "energy_storage" in pats[-1]


def test_solis_modbus_chosen_by_hand_gives_way():
    c = C.Controller.__new__(C.Controller)
    st = {"inverter_profile": "solis_modbus"}
    c.ov = SimpleNamespace(settings=st, save=lambda d, who=None: st.update(d))
    c.entities = {"battery": ENTS, "car": []}
    c.platforms = {"battery": "solis", "car": None}
    c.model, c.regs = None, {}
    c._mend_wrong_profile()
    assert st["inverter_profile"] == "solis_cloud"


def test_solax_modbus_solis_keeps_its_own():
    ents = ["button.solax_update_charge_discharge_times", "number.solax_backup_mode_soc",
            "number.solax_battery_control_override_charge_power", "select.solax_energy_storage_control_switch",
            "select.solax_battery_control_override"]
    assert adapters.guess_profile(ents, {"solax_modbus"}) == "solis_solax"
