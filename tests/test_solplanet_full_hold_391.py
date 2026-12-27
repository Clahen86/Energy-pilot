"""#391: at 100 % SolPlanet's hold wrote soc_min 100 with soc_max 100 - refused, and the battery charged the car."""
from energy_pilot.adapters import PROFILES, resolve

ENTS = ["number.ai_hb_g2_series_soc_min", "number.ai_hb_g2_series_soc_max", "select.ai_hb_g2_series_work_mode"]


def test_hold_at_full_keeps_soc_min_below_max():
    calls = resolve(PROFILES["solplanet"]["hold"], ENTS, {"soc_floor": 100, "soc_floor_below_full": 99, "min_soc": 10})
    vals = {c["data"]["entity_id"]: c["data"].get("value") for c in calls if c["service"] == "set_value"}
    assert float(vals["number.ai_hb_g2_series_soc_min"]) < float(vals["number.ai_hb_g2_series_soc_max"])
