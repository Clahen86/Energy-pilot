"""EcoFlow PowerOcean through ef_powerocean_tcpmodbus: found by itself (#123 in the reports)."""
from energy_pilot.adapters import guess_profile

ENTS = ["number.garage_ecoflow_powerocean_battery_charge_power", "number.garage_ecoflow_powerocean_battery_discharge_power",
        "select.garage_ecoflow_powerocean_battery_mode", "switch.garage_ecoflow_powerocean_modbus_control",
        "number.garage_ecoflow_powerocean_battery_reserve"]


def test_found_by_its_integration():
    assert guess_profile(ENTS, {"ef_powerocean_tcpmodbus"}) == "ef_powerocean"
