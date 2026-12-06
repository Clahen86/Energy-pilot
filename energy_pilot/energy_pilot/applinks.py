"""Phone links: Energy Pilot opened straight from a phone's home screen, without Home Assistant's login.

The companion integration serves /energy_pilot/app/<token>/ and passes the token on (X-EP-Link). Each link has a name
("Mum's phone"), may only look or also change things, and can be deleted on its own - the others keep working. A link
never manages links. The token is the key: long and random; one that leaks is deleted and a new one made.
"""

from __future__ import annotations

import secrets
import time
from typing import Any

HEADER = "X-EP-Link"
MAX = 20
USED_EVERY = 600  # "last used" kept to ten minutes, so a phone looking doesn't write the settings all the time


def links(settings: dict[str, Any]) -> list[dict[str, Any]]:
    return [x for x in (settings.get("app_links") or []) if isinstance(x, dict) and x.get("token")]


def find(settings: dict[str, Any], token: str | None) -> dict[str, Any] | None:
    if not token or len(token) < 20:
        return None
    return next((x for x in links(settings) if secrets.compare_digest(str(x["token"]), token)), None)


def make(name: str, control: bool) -> dict[str, Any]:
    return {"id": secrets.token_hex(4), "token": secrets.token_urlsafe(24), "name": (name or "").strip()[:40] or "Phone",
            "control": bool(control), "made": int(time.time()), "used": None}


# Never through a link, whatever it may: the links themselves, the diagnostics and help to the developer, the support
# conversation (it marks replies seen), and the lists of all Home Assistant's entities
NEVER = ("/api/app_links", "/api/diagnostics", "/api/report", "/api/share_profile", "/api/replies", "/api/suggest",
         "/api/entity_info")
# Settings a link never sees
PRIVATE = {"app_links", "replies", "replies_hidden", "replies_shown", "install_id", "change_log", "autofix_log"}


def allowed(link: dict[str, Any], method: str, path: str) -> bool:
    """What a link may: never the things above; only look unless it may change things."""
    if path.startswith(NEVER):
        return False
    return method in ("GET", "HEAD", "OPTIONS") or bool(link.get("control"))


def touch(link: dict[str, Any], now: float | None = None) -> bool:
    """Notes when it was used; True when that changed enough to be saved."""
    now = time.time() if now is None else now
    if link.get("used") and now - float(link["used"]) < USED_EVERY:
        return False
    link["used"] = int(now)
    return True


def shown(settings: dict[str, Any], base: str | None) -> list[dict[str, Any]]:
    """For the settings page (Home Assistant's own, never a link): name, rights, last used and the address."""
    root = (base or "").rstrip("/")
    return [{"id": x.get("id"), "name": x.get("name"), "control": bool(x.get("control")), "made": x.get("made"),
             "used": x.get("used"), "url": f"{root}/energy_pilot/app/{x['token']}/"} for x in links(settings)]
