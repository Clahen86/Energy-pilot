"""#383: on Intelligent Octopus Go, only the first charger (Octopus' own) makes the house cheap - an extra charger
charging a car is at the price there is."""
from energy_pilot.engine import supplier_car_w


def test_extra_charger_not_octopus():
    flow = {"ev": 7000.0, "ev_main": 0.0, "has": {"ev": True}}
    assert supplier_car_w({}, flow, None) == 0.0


def test_main_charger_counts():
    flow = {"ev": 9000.0, "ev_main": 7000.0, "has": {"ev": True}}
    assert supplier_car_w({}, flow, None) == 7000.0


def test_old_flow_without_ev_main():
    flow = {"ev": 7000.0, "has": {"ev": True}}
    assert supplier_car_w({}, flow, None) == 7000.0
