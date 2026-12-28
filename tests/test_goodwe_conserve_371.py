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


def test_a_car_on_the_sun_gets_standby():
    """Report 371 again: conserve fills the battery from the sun first, the car took from the grid - standby while a car
    charges on the sun."""
    from types import SimpleNamespace

    from energy_pilot.control import Controller

    reg = next(v for _, k, v in adapters.PROFILES["goodwe_ems"]["hold_car_sun"] if k == "select")[3:]
    assert adapters.pick_option(reg, OPTS) == "battery_standby"
    c = Controller.__new__(Controller)
    c.is_battery = lambda part: part == "battery"
    c.profile_steps = lambda part="battery": {k: adapters.PROFILES["goodwe_ems"][k] for k in ("normal", "hold", "hold_car_sun")}
    c._pool = lambda part="battery": ["select.goodwe_ems_mode"]
    c.ha = SimpleNamespace(states={"select.goodwe_ems_mode": {"state": "auto", "attributes": {"options": OPTS}}})
    c.regs_for = lambda part: None
    c.follow_wanted = lambda part: False
    c.emma_mode_ok = lambda: True
    c.ov = SimpleNamespace(settings={}, role=lambda r: None)
    c.regs = {}
    c.entities = {"battery": ["select.goodwe_ems_mode"]}
    c.platforms = {"battery": "goodwe"}
    c._fixed = lambda part, intent, calls: calls
    c._floor_from = lambda part, calls: calls
    c._zendure_shared = lambda: False
    c._sun_on = True
    calls = c._calls("battery", {"intent": "hold", "ctx": {}})
    assert any(x["data"].get("option") == "battery_standby" for x in calls), calls
    c._sun_on = False
    calls = c._calls("battery", {"intent": "hold", "ctx": {}})
    assert any(x["data"].get("option") == "conserve" for x in calls), calls
