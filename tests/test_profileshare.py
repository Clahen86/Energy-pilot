"""Sharing an own profile that passed the self-test: a ready piece of adapters.PROFILES, without the user's names."""

import ast

from energy_pilot import adapters, profileshare

CUSTOM = {
    "normal": [{"entity": "select.huset_inverter_work_mode", "kind": "select", "value": "Self Use"},
               {"entity": "number.huset_inverter_min_soc", "kind": "number", "value": "{min_soc}"}],
    "hold": [{"entity": "select.huset_inverter_work_mode", "kind": "select", "value": "Self Use"},
             {"entity": "number.huset_inverter_min_soc", "kind": "number", "value": "{soc}"}],
    "charge": [{"entity": "select.huset_inverter_work_mode", "kind": "select", "value": "Force Charge"}],
}
OK = [{"part": "battery", "step": s, "result": "ok"} for s in ("normal", "hold", "charge")]


def test_only_a_profile_that_passed_normal_hold_and_charge():
    assert profileshare.passed(OK)
    assert not profileshare.passed(OK[:2] + [{"part": "battery", "step": "charge", "result": "fixed"}])  # mended: not as written
    assert not profileshare.passed(OK[:2] + [{"part": "battery", "step": "charge", "result": "failed"}])
    assert not profileshare.passed(OK[:2])


def test_the_code_has_no_names_and_works_as_a_profile():
    src = profileshare.code(CUSTOM, "X1 Hybrid", "acme_modbus")
    assert "huset" not in src  # the user's own device name is gone
    prof = ast.literal_eval("{" + src.strip().rstrip(",") + "}")
    p = prof["acme_modbus_x1_hybrid"]
    assert p["platform"] == "acme_modbus" and p["match"] == "work_mode"
    # the patterns find the same controls on another house's inverter of the same kind
    other = ["select.garage_acme_work_mode", "number.garage_acme_min_soc"]
    hold = adapters.resolve(p["hold"], other, {"soc": 55, "min_soc": 10})
    assert [c["data"] for c in hold] == [{"entity_id": "select.garage_acme_work_mode", "option": "Self Use"},
                                         {"entity_id": "number.garage_acme_min_soc", "value": 55}]
    assert "```python" in profileshare.note(CUSTOM, "X1 Hybrid", "acme_modbus", "da")


def test_the_integrations_own_key_is_used_when_known():
    adapters.ALIASES["select.huset_inverter_arbejdstilstand"] = "select.tk_work_mode"
    try:
        st = profileshare.steps({"normal": [{"entity": "select.huset_inverter_arbejdstilstand", "kind": "select", "value": "A"}]})
        assert st["normal"][0][0] == r"select\..*work_mode$"  # the same in every language
    finally:
        adapters.ALIASES.pop("select.huset_inverter_arbejdstilstand", None)


def test_signature_changes_with_the_profile():
    assert profileshare.signature(CUSTOM) != profileshare.signature({**CUSTOM, "charge": []})


def test_export_only_when_its_own_step_passed_and_python_literals():
    c = {**CUSTOM, "export": [{"entity": "select.huset_inverter_work_mode", "kind": "select", "value": "Feed-in"}],
         "hold": CUSTOM["hold"] + [{"entity": "script.huset_hold", "kind": "script", "value": None}]}
    assert "export" not in profileshare.note(c, "X", "acme", "da", OK)
    assert '"export"' in profileshare.note(c, "X", "acme", "da", OK + [{"part": "battery", "step": "export", "result": "ok"}])
    assert "None)" in profileshare.code(c, "X", "acme") and "null" not in profileshare.code(c, "X", "acme")
