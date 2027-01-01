"""#242: the device picker under battery 2 and 3 did nothing (only the first list on the page was wired, and it saved
battery 1's device). Each now saves on its own battery, and nothing is asked when the device was found by itself."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

HTML = (Path(__file__).parent.parent / "energy_pilot" / "energy_pilot" / "frontend" / "index.html").read_text(encoding="utf-8")


def _fn(name):
    return re.search(rf"^function {name}\(.*?^}}", HTML, re.S | re.M).group(0)


def _js(expr):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    code = ('const esc = String, TBP = {dev: "Controls on", devH: "Pick the device", auto: "Found by itself"};\n'
            + _fn("batDevPick") + "\n" + _fn("withBatDevice") + f"\nconsole.log(JSON.stringify({expr}))")
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


DEVS = [{"id": "a", "name": "Zolder", "n": 9, "found": False}, {"id": "b", "name": "Studeerkamer", "n": 9, "found": True}]


def _pick(**kw):
    return _js(f"batDevPick('bat2', {json.dumps({'devices': DEVS, 'device': '', 'device_chosen': None, **kw})})")


def test_every_extra_battery_is_wired_with_its_own_part():
    assert 'querySelectorAll("[data-batdev]")' in HTML
    assert "checkView(control[k]?.profile, k)" in HTML
    assert "part ? batDevPick(part, pr)" in HTML


def test_found_by_itself_is_not_asked():
    got = _pick(device="b")
    assert "help-miss" not in got and "Found by itself: Studeerkamer" in got and 'data-batdev="bat2"' in got


def test_asked_only_when_nothing_was_found():
    got = _pick(devices=[{**d, "found": False} for d in DEVS])
    assert "help-miss" in got and "Found by itself" not in got


def test_the_choice_is_shown():
    got = _pick(device="a", device_chosen="a")
    assert "help-miss" not in got and '<option value="a" selected>' in got


def test_saved_on_the_right_battery():
    bats = [{"soc": "s.w", "watch": True}, {"soc": "s.2"}, {"name": "no level yet"}, {"soc": "s.3", "control_device": "a"}]
    got = _js(f"withBatDevice({json.dumps(bats)}, 'bat3', 'b')")
    assert got == [*bats[:3], {"soc": "s.3", "control_device": "b"}]
    assert _js(f"withBatDevice({json.dumps(bats)}, 'bat3', '')")[3]["control_device"] is None
    assert _js(f"withBatDevice({json.dumps(bats)}, 'bat4', 'b')") is None
