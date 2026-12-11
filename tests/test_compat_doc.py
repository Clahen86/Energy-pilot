"""docs/compatibility.md is made from the profiles: a new or changed profile means running training/compat.py again."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def test_catalogue_is_up_to_date():
    sys.path.insert(0, str(ROOT / "training"))
    import compat

    assert (ROOT / "docs" / "compatibility.md").read_text() == compat.main(), "run: PYTHONPATH=energy_pilot python training/compat.py > docs/compatibility.md"
    assert compat.REAL_USE <= set(compat.adapters.PROFILES)
