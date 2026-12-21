"""Files written so a power cut can't break them.

A plain write_text() first empties the file and then fills it: power gone in between (a Raspberry Pi's plug, a
crash) and the settings are an empty or half file - Energy Pilot then started from scratch and saved that over them.
Here a file is written next to itself, put on the disk, and only then takes the old one's place (all or nothing).
The settings and the savings also keep the copy before as ".bak": a file that can't be read is read from there.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)
_LOCK = threading.Lock()  # the plan runs in a thread (#216): one writer of a file at a time


def write(path: Path, text: str, backup: bool = False) -> None:
    """The whole text, or the file as it was. backup: the file before (when it is whole) is kept as <name>.bak."""
    with _LOCK:
        _write(Path(path), text, backup)


def _write(path: Path, text: str, backup: bool) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    if backup and path.exists():
        try:
            json.loads(path.read_text(encoding="utf-8"))  # only a whole file becomes the copy
            os.replace(path, _bak(path))
        except (OSError, ValueError):
            pass
    os.replace(tmp, path)
    try:  # the new name on the disk too
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def write_json(path: Path, data: Any, backup: bool = False, **dumps: Any) -> None:
    write(path, json.dumps(data, **dumps), backup=backup)


def read_json(path: Path) -> Any:
    """The file - or, when it is broken or gone, the copy before. Raises like json/OSError when neither can be read."""
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        bak = _bak(path)
        if not bak.exists():
            raise
        data = json.loads(bak.read_text(encoding="utf-8"))
        if path.exists():
            _LOGGER.warning("%s couldn't be read (%s) - the copy from before was used", path.name, err)
        return data


def _bak(path: Path) -> Path:
    return path.with_name(path.name + ".bak")
