"""#186: Fronius GEN24 through Home Assistant's own integration (Modbus control) - found in German too."""
from energy_pilot import adapters

P = adapters.PROFILES["fronius"]
DE = {"number.wr_ladeleistung_der_batterie": "battery_charge_power_limit",
      "number.wr_entladeleistung_der_batterie": "battery_discharge_power_limit",
      "switch.wr_begrenzung_der_batterieladeleistung": "battery_charge_power_limit_enabled",
      "switch.wr_entladeleistung_der_batterie": "battery_discharge_power_limit_enabled",
      "switch.wr_aus_dem_netz": "battery_grid_charging"}
EN = ["number.gen24_battery_charge_power_limit", "number.gen24_battery_discharge_power_limit",
      "switch.gen24_battery_charge_power_limiting", "switch.gen24_battery_discharge_power_limiting",
      "switch.gen24_battery_grid_charging"]
STEPS = {k: P[k] for k in ("normal", "hold", "charge", "export")}


def _calls(intent, ents, rate=40):
    return adapters.resolve(P[intent], ents, {"rate": rate})


def test_all_found_in_english():
    adapters.ALIASES = {}
    assert not adapters.missing(adapters.check(STEPS, EN))


def test_all_found_in_german_by_translation_key():
    adapters.ALIASES = {e: adapters.alias_for(e, tk) for e, tk in DE.items()}
    try:
        assert not adapters.missing(adapters.check(STEPS, list(DE)))
        c = _calls("charge", list(DE))
        assert {"entity_id": "number.wr_entladeleistung_der_batterie", "value": -40.0} in [x["data"] for x in c] or \
            any(x["data"].get("entity_id") == "number.wr_entladeleistung_der_batterie" and float(x["data"]["value"]) == -40 for x in c)
    finally:
        adapters.ALIASES = {}


def _vals(calls):
    return {x["data"]["entity_id"]: x["data"].get("value", x["service"]) for x in calls}


def test_the_limits_never_sum_below_zero_and_grid_charging():
    for intent, ch, dis, grid in (("normal", 100, 100, "turn_off"), ("hold", 100, 0, "turn_off"),
                                  ("charge", 100, -40, "turn_on"), ("export", -40, 100, "turn_off")):
        c = _calls(intent, EN)
        v = _vals(c)
        assert float(v["number.gen24_battery_charge_power_limit"]) == ch
        assert float(v["number.gen24_battery_discharge_power_limit"]) == dis
        assert v["switch.gen24_battery_grid_charging"] == grid
        # the limit set to 100 is written before the one that goes negative
        nums = [x["data"] for x in c if x["domain"] == "number"]
        assert float(nums[0]["value"]) >= 0
