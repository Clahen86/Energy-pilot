"""#223: Huawei - a daily counter paired with a lifetime one in the Energy dashboard, the totals on the EMMA."""

from energy_pilot.battcount import candidates

KWH = {"attributes": {"unit_of_measurement": "kWh"}, "state": "1"}


def test_mixed_energy_pair_gives_way_to_the_integrations_totals():
    ents = [{"entity_id": "sensor.batterijen_batterijpercentage", "device_id": "bat", "platform": "huawei_solar"},
            {"entity_id": "sensor.meterkast_emma_energy_charged_today", "device_id": "emma", "platform": "huawei_solar"},
            {"entity_id": "sensor.meterkast_emma_total_charged_energy", "device_id": "emma", "platform": "huawei_solar"},
            {"entity_id": "sensor.meterkast_emma_total_discharged_energy", "device_id": "emma", "platform": "huawei_solar"}]
    states = {e["entity_id"]: KWH for e in ents[1:]}
    eb = {"stat_energy_to": "sensor.meterkast_emma_energy_charged_today", "stat_energy_from": "sensor.meterkast_emma_total_discharged_energy"}
    f = candidates(ents, states, "sensor.batterijen_batterijpercentage", eb)
    assert f["in"] == "sensor.meterkast_emma_total_charged_energy" and f["out"] == "sensor.meterkast_emma_total_discharged_energy"
    assert f["daily"] == [False, False]


def test_mixed_pair_still_used_when_nothing_better():
    eb = {"stat_energy_to": "sensor.x_energy_charged_today", "stat_energy_from": "sensor.x_total_discharged_energy"}
    states = {"sensor.x_energy_charged_today": KWH, "sensor.x_total_discharged_energy": KWH}
    assert candidates([], states, None, eb)["source"] == "energy"


def test_a_matching_energy_pair_is_kept():
    eb = {"stat_energy_to": "sensor.a_total_charged_energy", "stat_energy_from": "sensor.a_total_discharged_energy"}
    states = {"sensor.a_total_charged_energy": KWH, "sensor.a_total_discharged_energy": KWH}
    assert candidates([], states, None, eb)["in"] == "sensor.a_total_charged_energy"


def test_the_ev_chargers_total_is_never_the_batterys_in():
    """#223: Huawei's SCharger has a "total charged energy" too - the pair comes from one device, the EMMA."""
    ents = [{"entity_id": "sensor.batterijen_batterijpercentage", "device_id": "bat", "platform": "huawei_solar"},
            {"entity_id": "sensor.charger_charger_total_charged_energy", "device_id": "chg", "platform": "huawei_solar"},
            {"entity_id": "sensor.meterkast_emma_total_charged_energy", "device_id": "emma", "platform": "huawei_solar"},
            {"entity_id": "sensor.meterkast_emma_total_discharged_energy", "device_id": "emma", "platform": "huawei_solar"}]
    states = {e["entity_id"]: KWH for e in ents[1:]}
    f = candidates(ents, states, "sensor.batterijen_batterijpercentage")
    assert f["in"] == "sensor.meterkast_emma_total_charged_energy" and f["out"] == "sensor.meterkast_emma_total_discharged_energy"
