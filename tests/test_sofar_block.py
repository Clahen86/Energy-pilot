"""Sofar ME 3000-SP / ZCS 3000SP: Work Mode and the timed settings (0x1200-0x1206) refused one by one ("bad value")
- written as one block, the way its owners do by hand."""

from energy_pilot import adapters, registers


def _w(addr, v, dev="d1"):
    return {"domain": "solarman", "service": "write_multiple_registers", "data": {"device": dev, "address": addr, "values": [v]}}


RAW = {a: 0 for a in range(0x1200, 0x1207)}


def test_the_timed_settings_go_in_one_write():
    calls = [_w(0x1205, 0), _w(0x1206, 0), _w(0x1201, 0), _w(0x1202, 0), _w(0x1203, 0), _w(0x1204, 0), _w(0x1200, 2)]
    out = registers.merge(calls, (0x1200, 7), RAW)
    assert out == [{"domain": "solarman", "service": "write_multiple_registers",
                    "data": {"device": "d1", "address": 0x1200, "values": [2, 0, 0, 0, 0, 0, 0]}}]


def test_what_isnt_written_keeps_the_inverters_value():
    out = registers.merge([_w(0x1200, 2), _w(0x1205, 1000)], (0x1200, 7), {**RAW, 0x1206: 500})
    assert out[0]["data"]["values"] == [2, 0, 0, 0, 0, 1000, 500]


def test_control_merges_only_a_whole_block_never_old_readings():
    regs = {"controls": registers.MAPS["sofar_me"][0]["controls"], "raw": RAW, "device": "d1", "field": "address",
            "block": registers.MAPS["sofar_me"][0]["block"]}
    calls = adapters.resolve([(r"select\..*(?<!energy_pattern_)work_mode$", "select", "Timed"),
                              (r"number\..*timed_charge_power$", "number", "{power_w}")], [], {"power_w": 1000}, regs)
    assert [c["data"]["address"] for c in calls] == [0x1200, 0x1205]  # two of seven: sent as they are


def test_a_single_write_and_other_calls_stay_as_they_are():
    other = {"domain": "select", "service": "select_option", "data": {"entity_id": "select.x", "option": "a"}}
    assert registers.merge([_w(0x1200, 0), other], (0x1200, 7), RAW) == [_w(0x1200, 0), other]
    assert registers.merge([_w(0x1200, 2), _w(0x1201, 0)], (0x1200, 7), {}) == [_w(0x1200, 2), _w(0x1201, 0)]  # unknown rest
    assert registers.merge([_w(0x1200, 2), _w(0x1201, 0)], None, RAW) == [_w(0x1200, 2), _w(0x1201, 0)]


def test_resolve_writes_the_block_for_the_me_profile():
    steps = adapters.PROFILES["sofar_me"]["charge"]
    regs = {"controls": registers.MAPS["sofar_me"][0]["controls"], "raw": RAW, "device": "d1", "field": "address",
            "block": registers.MAPS["sofar_me"][0]["block"]}
    ctx = {"power_w": 1000, "target": 80, "rate": 1, "now_from": "11:00", "now_to": "15:00", "lease_from": "11:00",
           "lease_to": "15:00", "park1_from": "23:00", "park1_to": "23:01", "park2_from": "23:30", "park2_to": "23:31"}
    calls = adapters.resolve(steps, [], ctx, regs)
    regs_calls = [c for c in calls if c["domain"] == "solarman"]
    assert len(regs_calls) == 1 and regs_calls[0]["data"]["address"] == 0x1200 and len(regs_calls[0]["data"]["values"]) == 7
    assert regs_calls[0]["data"]["values"][0] == 2  # Timed
