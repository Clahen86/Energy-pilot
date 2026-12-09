"""#149: on Intelligent Flux with the battery not linked in the Octopus app, the owner frees Energy Pilot."""
from types import SimpleNamespace

from energy_pilot.control import Controller

ST = {"sensor.octopus_energy_electricity_x_current_rate": {"state": "0.24", "attributes": {"tariff": "E-1R-INTELLI-FLUX-IMPORT-23-07-14-H"}}}


def _c(settings):
    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(states=ST)
    c.ov = SimpleNamespace(settings=settings, role=lambda r: None)
    c.is_battery = lambda part: part == "battery"
    c.profile_steps = lambda part="battery": {"hold": []}
    c.check = lambda part="battery": {}
    return c


def test_supplier_blocks_until_owner_says_no():
    assert _c({}).blocked("battery") == "supplier"
    assert _c({"supplier_ok": True}).blocked("battery") != "supplier"
