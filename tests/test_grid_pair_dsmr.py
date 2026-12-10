"""#164 (Energy-pilot): DSMR's P1 meter has "Power consumption" and "Power production", both positive."""
from test_grid_pair import kw, ov


def test_dsmr_pairs():
    for buy, sell in (("sensor.electricity_meter_energieverbruik", "sensor.electricity_meter_energieproductie"),
                      ("sensor.electricity_meter_power_consumption", "sensor.electricity_meter_power_production"),
                      ("sensor.stromzahler_bezug", "sensor.stromzahler_einspeisung")):
        o = ov(buy, {buy: kw(0), sell: kw(2)})
        assert o.grid_pair() == (buy, sell)
