"""EDF Tempo through Tarif EDF: taken by itself, and a picked Tempo sensor wins over "spot" (#228 reports)."""

import json

from energy_pilot.overview import Overview


def _states():
    s = {"sensor.tarif_actuel_tempo_6kva_ttc": "0.1921", "sensor.tarif_tempo_couleur_aujourd_hui": "blanc",
         "sensor.tarif_tempo_couleur_demain": "bleu"}
    for c, hc, hp in (("bleu", 0.1356, 0.1654), ("blanc", 0.1536, 0.1921), ("rouge", 0.1615, 0.7295)):
        s[f"sensor.tarif_{c}_tempo_heures_creuses_ttc"] = str(hc)
        s[f"sensor.tarif_{c}_tempo_heures_pleines_ttc"] = str(hp)
    return {k: {"state": v, "attributes": {}} for k, v in s.items()}


def ov(tmp_path, settings, states=None):
    class HA:
        config = {"time_zone": "Europe/Paris"}

    HA.states = _states() if states is None else states
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": {}, **settings}))
    return Overview(HA(), tmp_path)


def test_tempo_is_taken_by_itself(tmp_path):
    assert ov(tmp_path, {}).role("price") == "sensor.tarif_actuel_tempo_6kva_ttc"


def test_picked_tempo_wins_over_spot(tmp_path):
    o = ov(tmp_path, {"price_source": "spot", "roles": {"price": "sensor.tarif_actuel_tempo_6kva_ttc"}})
    assert o.role("price") == "sensor.tarif_actuel_tempo_6kva_ttc"


def test_other_choices_are_kept(tmp_path):
    assert ov(tmp_path, {"roles": {"price": ""}}).role("price") is None  # switched off by the user
    assert ov(tmp_path, {"price_source": "tou", "tou": [{"from": "00:00", "price": 0.2}]}).role("price") is None
    assert ov(tmp_path, {"price_source": "spot"}, states={}).role("price") is None  # no Tempo: as before
