"""#371: GoodWe EMS hold was battery_standby - the sun couldn't charge the battery, the surplus was sold. Now conserve,
standby only without it."""
from energy_pilot import adapters

OPTS = ["auto", "charge_pv", "discharge_pv", "import_ac", "export_ac", "conserve", "off_grid", "battery_standby",
        "buy_power", "sell_power", "charge_battery", "discharge_battery"]


def _hold_re():
    return next(v for _, k, v in adapters.PROFILES["goodwe_ems"]["hold"] if k == "select")[3:]


def test_hold_picks_conserve():
    assert adapters.pick_option(_hold_re(), OPTS) == "conserve"


def test_standby_only_without_conserve():
    assert adapters.pick_option(_hold_re(), [o for o in OPTS if o != "conserve"]) == "battery_standby"
