"""#168: Renault's "seuil du SoC pour le CVC" (the climate control's limit, 8 %) was taken as the car's level - the car
was full at 80 %, and Energy Pilot kept starting it."""
from energy_pilot.detect import car_socs, fits_role

A = {"unit_of_measurement": "%", "device_class": "battery"}


def test_threshold_is_not_the_level():
    assert not fits_role("ev_soc", "sensor.all_house_megane_electrique_seuil_du_soc_pour_le_cvc", A, "renault")
    assert fits_role("ev_soc", "sensor.megane_battery_level", A, "renault")
    assert fits_role("ev_soc", "sensor.mini_cooper_se_state_of_charge", A, "bmw_connected_drive")


def test_not_offered():
    ents = [{"entity_id": "sensor.megane_seuil_du_soc_pour_le_cvc", "platform": "renault", "device_id": "d"},
            {"entity_id": "sensor.megane_battery_level", "platform": "renault", "device_id": "d"}]
    states = {e["entity_id"]: {"state": "50", "attributes": A} for e in ents}
    assert [c["entity_id"] for c in car_socs(ents, [], states)] == ["sensor.megane_battery_level"]
