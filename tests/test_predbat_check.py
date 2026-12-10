"""Checked against other tools' templates: Solis FB00 holds without grid charging, a Powerwall's reserve stays in
0-80 % or 100 % (newer firmware ignores 81-99), Sunsynk keeps the generator allowed on normal and hold."""
from energy_pilot.adapters import PROFILES, fill, pick_option


def test_solis_hold_no_grid_charging():
    pat = PROFILES["solis_solax_fb00"]["hold"][0][2][3:]
    opts = ["Self-Use", "Backup/Reserve", "Backup/Reserve - No Grid Charging", "Feed-in priority"]
    assert pick_option(pat, opts) == "Backup/Reserve - No Grid Charging"
    assert pick_option(pat, ["Self-Use", "Backup/Reserve"]) == "Backup/Reserve"


def test_powerwall_reserve_range():
    assert fill("{pw_hold}", {"soc_floor": 85}) == 80
    assert fill("{pw_hold}", {"soc_floor": 40}) == 40
    assert fill("{pw_target}", {"target": 90}) == 100
    assert fill("{pw_target}", {"target": 70}) == 70


def test_sunsynk_allows_generator():
    pat = PROFILES["sunsynk"]["normal"][-1][2][3:]
    assert pick_option(pat, ["No Grid or Gen", "Allow Grid", "Allow Gen", "Allow Grid & Gen"]) == "Allow Gen"
    assert pick_option(pat, ["No Grid", "Allow Grid"]) == "No Grid"
