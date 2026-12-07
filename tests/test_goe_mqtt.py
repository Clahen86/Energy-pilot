"""go-e over MQTT (#113): current and Force state by its select, the words it has."""
from energy_pilot import adapters, detect

ENTS = ["number.go_echarger_265216_amp", "select.go_echarger_265216_frc", "button.go_echarger_265216_frc_2",
        "number.go_echarger_265216_ate", "sensor.go_echarger_265216_nrg"]


def test_charge_and_stop():
    p = adapters.CHARGER_SERVICES["goecharger_mqtt"]
    got = adapters.resolve(p["charge"], ENTS, {"current": 10})
    assert [(c["data"].get("entity_id"), c["data"].get("value", c["data"].get("option"))) for c in got] == \
        [("number.go_echarger_265216_amp", 10), ("select.go_echarger_265216_frc", "charge")]
    stop = adapters.resolve(p["stop"], ENTS, {})
    assert stop[0]["data"]["option"] == "dont_charge"


def test_is_a_charger():
    assert "goecharger_mqtt" in detect.CHARGERS
