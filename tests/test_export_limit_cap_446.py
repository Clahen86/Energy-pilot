"""#446: the export limit can't be set above the grid connection (the import limit, the main fuse) - and the panel
says what the fuse is in amps (25 A on three phases ≈ 17 kW)."""
from pathlib import Path

from energy_pilot.web import cap_export, clean_settings

PANEL = Path(__file__).resolve().parents[1] / "energy_pilot" / "energy_pilot" / "frontend" / "index.html"


def test_export_limit_above_the_import_limit_is_brought_down():
    assert cap_export(clean_settings({"export_limit_kw": "25"}), {"import_limit_kw": 17})["export_limit_kw"] == 17


def test_a_limit_within_the_fuse_or_empty_stays():
    assert cap_export({"export_limit_kw": 10.0}, {"import_limit_kw": 17})["export_limit_kw"] == 10.0
    assert cap_export({"export_limit_kw": ""}, {"import_limit_kw": 17})["export_limit_kw"] == ""
    assert cap_export({"export_limit_kw": 30.0}, {})["export_limit_kw"] == 30.0  # no import limit known: left as it is


def test_lowering_the_import_limit_brings_a_set_export_limit_along():
    assert cap_export({"import_limit_kw": 11.0}, {"import_limit_kw": 17, "export_limit_kw": 15})["export_limit_kw"] == 11.0
    assert "export_limit_kw" not in cap_export({"import_limit_kw": 20.0}, {"export_limit_kw": 15})


def test_other_settings_untouched():
    assert cap_export({"style": "cheapest"}, {"import_limit_kw": 17}) == {"style": "cheapest"}


def test_panel_caps_the_field_and_shows_amps_in_every_language():
    s = PANEL.read_text(encoding="utf-8")
    assert 'numIn("export_limit_kw", "", "0.1", "kW", v.import_limit_kw)' in s
    block = s[s.index("const T_GRIDCAP = {"):s.index("function gridCapT")]
    for lang in ("da", "en", "pl", "de", "fr", "nl", "sv", "nb", "it"):
        assert f"  {lang}: {{ most:" in block and "{a} A" in block
    assert "kw * 1000 / 690" in s  # 17 kW ≈ 25 A
