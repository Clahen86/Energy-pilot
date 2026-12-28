#!/usr/bin/env python3
"""The Home Assistant integration has ONE source: custom_components/energy_pilot at the repo's root (what HACS installs).

The app's Docker build only sees energy_pilot/, so it carries a copy at energy_pilot/integration/energy_pilot (put into
Home Assistant by the app when HACS didn't). This copies the source there - without the HACS marker, so the app knows
its own copy from HACS's and never overwrites a HACS install. The old companion repository gets the same code with an
extra marker that tells its users to switch (custom_components/energy_pilot/installed_from_old_repo).

    python scripts/sync_integration.py            copy
    python scripts/sync_integration.py --check    exit 1 when the copy differs (CI, tests, the release script)
    python scripts/sync_integration.py --old DIR  also copy into the old companion repo at DIR
"""

from __future__ import annotations

import filecmp
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "custom_components" / "energy_pilot"
BUNDLED = ROOT / "energy_pilot" / "integration" / "energy_pilot"
HACS_MARK = "installed_from_hacs"
OLD_MARK = "installed_from_old_repo"
SKIP = {"__pycache__", HACS_MARK, OLD_MARK}


def _files(d: Path) -> dict[str, Path]:
    return {str(p.relative_to(d)): p for p in sorted(d.rglob("*"))
            if p.is_file() and not any(part in SKIP for part in p.relative_to(d).parts) and p.suffix != ".pyc"}


def differences(a: Path = SOURCE, b: Path = BUNDLED) -> list[str]:
    fa, fb = _files(a), _files(b) if b.is_dir() else {}
    out = [f"only in {a.name} source: {k}" for k in fa.keys() - fb.keys()]
    out += [f"only in the copy: {k}" for k in fb.keys() - fa.keys()]
    out += [f"differs: {k}" for k in fa.keys() & fb.keys() if not filecmp.cmp(fa[k], fb[k], shallow=False)]
    return sorted(out)


def copy(dst: Path, marks: tuple[str, ...] = ()) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(SOURCE, dst, ignore=shutil.ignore_patterns(*SKIP, "*.pyc"))
    for m in marks:
        (dst / m).write_text("")


def main(argv: list[str]) -> int:
    if "--check" in argv:
        diff = differences()
        for line in diff:
            print(line)
        if diff:
            print("energy_pilot/integration/energy_pilot is not the same as custom_components/energy_pilot - run scripts/sync_integration.py")
        return 1 if diff else 0
    copy(BUNDLED)
    if "--old" in argv:
        old = Path(argv[argv.index("--old") + 1]) / "custom_components" / "energy_pilot"
        copy(old, (HACS_MARK, OLD_MARK))
    print("synced")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
