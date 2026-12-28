"""One source for the Home Assistant integration: the repo root's custom_components/energy_pilot (HACS). The app's
copy (energy_pilot/integration/energy_pilot, built into its image) must be the same - scripts/sync_integration.py."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _sync():
    spec = importlib.util.spec_from_file_location("sync_integration", ROOT / "scripts" / "sync_integration.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_apps_copy_is_the_same_as_the_source():
    assert _sync().differences() == [], "run scripts/sync_integration.py"


def test_markers_tell_the_copies_apart():
    src = ROOT / "custom_components" / "energy_pilot"
    assert (src / "installed_from_hacs").exists()  # a HACS install: the app never overwrites it (companion.py)
    assert not (src / "installed_from_old_repo").exists()
    bundled = ROOT / "energy_pilot" / "integration" / "energy_pilot"
    assert not (bundled / "installed_from_hacs").exists() and not (bundled / "installed_from_old_repo").exists()


def test_a_difference_is_found(tmp_path):
    s = _sync()
    src, dst = tmp_path / "a", tmp_path / "b"
    (src / "translations").mkdir(parents=True)
    (src / "x.py").write_text("1")
    (src / "translations" / "da.json").write_text("{}")
    (src / "installed_from_hacs").write_text("")
    import shutil

    shutil.copytree(src, dst)
    (dst / "installed_from_hacs").unlink()
    assert s.differences(src, dst) == []  # the marker doesn't count
    (dst / "x.py").write_text("2")
    assert s.differences(src, dst) == ["differs: x.py"]
