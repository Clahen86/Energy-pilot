"""#453: the main fuse per phase with more meters than one (a Victron VM-3P75CT grid meter, a GX, a MultiPlus-II and an
SMA inverter all show a current per phase): the three picked in Settings, else the grid meter's own device's, else found
by name as before."""

from energy_pilot import phases


def _a(v=3):
    return {"state": str(v), "attributes": {"unit_of_measurement": "A", "device_class": "current"}}


def _three(fmt):
    return {fmt.format(n=n): _a() for n in (1, 2, 3)}


VM = _three("sensor.vm_3p75ct_hq2533n9zjd_current_l{n}")
GX = _three("sensor.gx_device_grid_l{n}_current")
MP = _three("sensor.multiplus_ii_ac_in_l{n}_current")
SMA = _three("sensor.sn_3012345678_grid_current_l{n}")
ALL = {**VM, **GX, **MP, **SMA, "sensor.vm_3p75ct_hq2533n9zjd_power": {"state": "900", "attributes": {"unit_of_measurement": "W"}}}
VM_IDS = [f"sensor.vm_3p75ct_hq2533n9zjd_current_l{n}" for n in (1, 2, 3)]
SLIMME = {"sensor.current_phase_l1": _a(22), "sensor.current_phase_l2": _a(4), "sensor.current_phase_l3": _a(5)}


def test_several_meters_are_not_guessed():
    assert phases.find(ALL) is None


def test_the_three_picked_in_settings_win():
    pick = ["sensor.gx_device_grid_l1_current", "sensor.gx_device_grid_l2_current", "sensor.gx_device_grid_l3_current"]
    assert phases.find(ALL, pick, "sensor.vm_3p75ct_hq2533n9zjd_power") == pick
    # half picked, a sensor gone or the same one twice: found as if nothing was picked
    assert phases.find(ALL, [pick[0], "", ""], "sensor.vm_3p75ct_hq2533n9zjd_power") == VM_IDS
    assert phases.find(ALL, [pick[0], pick[1], "sensor.gone"]) is None
    assert phases.find(ALL, [pick[0], pick[0], pick[1]]) is None
    assert phases.find(SLIMME, "nonsense") == list(SLIMME)


def test_the_grid_meters_own_device_by_the_registry():
    reg = {e: {"entity_id": e, "device_id": "vm"} for e in [*VM, "sensor.vm_3p75ct_hq2533n9zjd_power"]}
    reg.update({e: {"entity_id": e, "device_id": "gx"} for e in GX})
    # named without the meter's own name in front: the device decides
    renamed = {f"sensor.net_l{n}_current": _a() for n in (1, 2, 3)}
    reg2 = {**reg, **{e: {"entity_id": e, "device_id": "vm"} for e in renamed}}
    for e in VM:
        reg2.pop(e)
    st = {**{k: v for k, v in ALL.items() if k not in VM}, **renamed}
    assert phases.find(st, None, "sensor.vm_3p75ct_hq2533n9zjd_power", reg2) == sorted(renamed)
    assert phases.find(ALL, None, "sensor.vm_3p75ct_hq2533n9zjd_power", reg) == VM_IDS
    # the GX chosen as the grid meter: the GX's grid phases, not the MultiPlus' or the SMA's
    reg["sensor.gx_device_grid_power"] = {"entity_id": "sensor.gx_device_grid_power", "device_id": "gx"}
    assert phases.find(ALL, None, "sensor.gx_device_grid_power", reg) == sorted(GX)


def test_the_grid_meters_own_device_without_the_registry_by_its_name():
    assert phases.find(ALL, None, "sensor.vm_3p75ct_hq2533n9zjd_power") == VM_IDS
    assert phases.find(ALL, None, "sensor.gx_device_grid_power") == sorted(GX)
    assert phases.find(ALL, None, "sensor.power") is None  # no name of its own to go by


def test_victron_named_meters_are_found_by_themselves():
    vm = _three("sensor.victron_vm_3p75ct_current_l{n}")
    gx = _three("sensor.victron_gx_grid_l{n}_current")
    inv = _three("sensor.victron_multiplus_ac_out_l{n}_current")
    assert phases.find({**vm, **gx, **inv}) == sorted(vm)  # the brand, but clearly a meter
    # the device's model says it is a meter
    em = _three("sensor.victron_cgwacs_l{n}_current")
    reg = {e: {"entity_id": e, "device_id": "m"} for e in em}
    assert phases.find({**em, **gx}, registry=reg, devices={"m": {"model": "VM-3P75CT"}}) == sorted(em)
    assert phases.find({**em, **gx}) is None


def test_an_inverters_own_currents_on_the_grid_device_are_not_the_meter():
    # A Growatt / Deye read as the grid meter: its own phase currents are its output, the DSMR meter is found as before
    growatt = _three("sensor.growatt_grid_current_l{n}")
    reg = {e: {"entity_id": e, "device_id": "inv"} for e in [*growatt, "sensor.growatt_grid_power"]}
    assert phases.find({**SLIMME, **growatt}, None, "sensor.growatt_grid_power", reg) == list(SLIMME)
    assert phases.find({**SLIMME, **growatt}, None, "sensor.growatt_grid_power") == list(SLIMME)
    deye = _three("sensor.deye_grid_current_l{n}")
    assert phases.find(deye, None, "sensor.deye_grid_power") is None


def test_the_old_single_meter_still_found_by_itself():
    assert phases.find(SLIMME) == list(SLIMME)
    assert phases.find(SLIMME, None, "sensor.electricity_meter_power_consumption") == list(SLIMME)
    hw = _three("sensor.p1_meter_active_current_phase_{n}")
    assert phases.find(hw, None, "sensor.p1_meter_active_power") == sorted(hw)


def test_a_frozen_or_nan_phase_is_not_read_on_a_picked_meter_either():
    pick = sorted(GX)
    st = {**GX, pick[1]: {"state": "nan"}}
    assert phases.room_a(st, phases.find(st, pick) or pick, 25) is None
    old = "2026-12-31T00:00:00+00:00"
    frozen = {e: {"state": "5", "last_updated": old} for e in pick}
    assert phases.worst(frozen, pick) is None


def test_the_pick_list_offers_every_sensor_in_amps():
    opts = phases.options({**GX, "sensor.x_power": {"state": "1", "attributes": {"unit_of_measurement": "W"}}})
    assert sorted(o["entity_id"] for o in opts) == sorted(GX)
