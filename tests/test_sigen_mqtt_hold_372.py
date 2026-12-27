"""#372: sigenergy2mqtt hold in "Command Discharging (PV first)" exported the battery at 5 kW. Hold is now its own
self-consumption with the discharge limit 0."""
from energy_pilot.adapters import PROFILES


def test_hold_is_self_consumption_with_zero_discharge():
    hold = PROFILES["sigen_mqtt"]["hold"]
    modes = [v for pat, kind, v in hold if kind == "select"]
    assert modes == ["Maximum Self-consumption (Default)"]
    assert not any("Discharging" in str(v) for _, _, v in hold)
    i_lim = next(i for i, (pat, _, v) in enumerate(hold) if "discharging_limit" in pat)
    i_mode = next(i for i, (_, kind, _) in enumerate(hold) if kind == "select")
    assert hold[i_lim][2] == "0" and i_mode < i_lim
