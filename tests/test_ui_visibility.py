"""Only what the house has is shown - but never hidden by mistake (feedback on #190): the settings page rendered
headlessly (node) for several setups."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
HTML = HERE.parent / "energy_pilot" / "energy_pilot" / "frontend" / "index.html"


@pytest.fixture(scope="module")
def seen():
    if not shutil.which("node"):
        pytest.skip("node not installed")
    out = subprocess.run(["node", str(HERE / "ui_visibility.cjs"), str(HTML)], capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_nothing_set_up_shows_no_parts_but_keeps_the_setup_pickers(seen):
    s = seen["nothing"]
    assert not (s["batt"] or s["car"] or s["panels"] or s["curtail"] or s["pt"])  # DK: no power tariff row
    assert s["evPowerOpen"] and s["evSessionFolded"]  # the car's main picker open, its extras folded - not gone


def test_never_hidden_by_mistake(seen):
    assert seen["battOnlyPower"]["batt"]  # a battery with only a power sensor
    assert seen["battPickedGone"]["batt"]  # the chosen sensor is away - the section stays to fix it
    assert seen["carGone"]["car"]


def test_shown_where_it_belongs(seen):
    s = seen["sunSE"]
    assert s["panels"] and s["curtail"] and s["pt"]
    assert seen["dkPtSet"]["pt"]  # typed in: always shown
    assert seen["curtailOnNoSun"]["curtail"]  # switched on: always shown
    assert seen["carFound"]["car"] and not seen["carFound"]["evSessionFolded"]  # found: not folded
