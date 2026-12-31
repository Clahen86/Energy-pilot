"""#451: the first charger's "at most" kWh field was gone when it had never been set (ev.cap null) - the extra
chargers showed theirs. Now an empty field (placeholder 20) like theirs; a set value keeps the slider."""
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
    out = subprocess.run(["node", str(HERE / "ev_cap_unset_451.cjs"), str(HTML)], capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_first_charger_shows_an_empty_kwh_field_when_never_set(seen):
    assert seen["unset"] == {"cap": True, "num": True, "range": False, "full": True}


def test_a_set_value_keeps_the_slider(seen):
    assert seen["set"] == {"cap": True, "num": False, "range": True, "full": True}


def test_an_empty_field_saves_nothing():
    assert 'if (cap.value !== "") evSet({ cap: Number(cap.value) })' in HTML.read_text(encoding="utf-8")
