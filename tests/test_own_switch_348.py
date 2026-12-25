"""#348: a Growatt THOR (bobbesnl/growatt_thor: Start/Stop buttons and Max current, no switch). Energy Pilot's own
"Charge now" switch was chosen as the charger's switch: it only switched itself and the car never started."""
from energy_pilot import adapters as A
from energy_pilot import chargers
from energy_pilot import control as C

OWN = "switch.bryggers_energy_pilot_growatt_thor_ev_charger_lad_nu"
THOR = ["button.growatt_thor_ev_charger_start_charging", "button.growatt_thor_ev_charger_stop_charging",
        "number.growatt_thor_ev_charger_max_current"]


def test_the_thor_starts_by_its_buttons():
    on = A.charger_calls("charge", THOR, None, 16)
    assert on[0]["data"] == {"entity_id": "number.growatt_thor_ev_charger_max_current", "value": 16}
    assert on[-1]["data"] == {"entity_id": "button.growatt_thor_ev_charger_start_charging"}
    assert A.charger_calls("stop", THOR, None, 16)[0]["data"] == {"entity_id": "button.growatt_thor_ev_charger_stop_charging"}


class _Ov:
    settings = {"ev_switch": OWN}

    def role(self, _k):
        return None

    def save(self, d):
        self.settings.update(d)


def test_its_own_switch_is_never_the_chargers():
    ctl = C.Controller.__new__(C.Controller)
    ctl.ov, ctl._devices = _Ov(), {}
    ctl.ha = type("HA", (), {"states": {OWN: {"state": "off", "attributes": {"friendly_name": "Lad nu"}}}})()
    ctl.entities, ctl.platforms, ctl.car_devices = {"car": THOR}, {}, {}
    ctl.car_parts = lambda: []
    reg = [{"entity_id": OWN, "device_id": "ep", "platform": "energy_pilot"}]
    ctl._chosen_switches(reg, {e["entity_id"]: e for e in reg}, set())
    assert "car" not in ctl.chosen
    assert not chargers.switch_options(reg, {}, ctl.ha.states, [], set())
