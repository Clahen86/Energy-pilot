"""Sharing an own profile that works: "It works - share it, so others with this inverter get it by themselves".

A user who set up "Chosen by you" (any brand) and passed the self-test on the real system - normal, hold and charge all
done - is offered one tap to send it to the developer. It goes the same way as a report (the report receiver files it
in the private repository), as a ready piece of code for adapters.PROFILES: the developer checks it and puts it in,
and the next version finds that inverter by itself for everyone.

Nothing of the user's own names goes with it: each control becomes a pattern - the integration's own key for it (the
same in every language) where Home Assistant knows one, else the entity's name without the device's part.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from . import adapters

INTENTS = ("normal", "hold", "charge", "export")
NEEDED = ("normal", "hold", "charge")  # passed on the real system before it may be shared


def _object(entity: str) -> str:
    return entity.split(".", 1)[-1]


def _strip_device(entities: list[str]) -> dict[str, str]:
    """entity -> its name without the part all of them share (the device's name: "growatt_sph_")."""
    objs = [_object(e) for e in entities]
    if len(objs) == 1:
        parts = objs[0].split("_")
        return {entities[0]: "_".join(parts[1:]) or objs[0]}
    common = objs[0]
    for o in objs[1:]:
        while common and not o.startswith(common):
            common = common[:-1]
    common = common[: common.rfind("_") + 1] if "_" in common else ""
    return {e: (_object(e)[len(common):] or _object(e)) for e in entities}


def pattern(entity: str, tail: str) -> str:
    """A profile pattern for a control: its domain, anything, its own name at the end."""
    alias = adapters.ALIASES.get(entity)
    key = alias.split(".tk_", 1)[1] if alias and ".tk_" in alias else tail
    return rf"{entity.split('.')[0]}\..*{re.escape(key)}$".replace("\\_", "_")


def steps(custom: dict[str, Any]) -> dict[str, list[tuple[str, str, Any]]]:
    ents = sorted({s["entity"] for i in INTENTS for s in custom.get(i) or [] if s.get("entity")})
    tails = _strip_device(ents) if ents else {}
    return {i: [(pattern(s["entity"], tails[s["entity"]]), s["kind"], s.get("value")) for s in custom.get(i) or [] if s.get("entity")]
            for i in INTENTS if custom.get(i)}


def passed(results: list[dict[str, Any]]) -> bool:
    """Normal, hold and charge all worked as they are - a step the test had to mend ("fixed") holds its working value
    elsewhere, so the profile as written isn't proven."""
    got = {r.get("step"): r.get("result") for r in results or [] if r.get("part") == "battery"}
    return all(got.get(i) == "ok" for i in NEEDED)


def tested(custom: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
    """The profile as shared: export only when its own step passed too."""
    ok_export = any(r.get("part") == "battery" and r.get("step") == "export" and r.get("result") == "ok" for r in results or [])
    return {i: v for i, v in custom.items() if i in NEEDED or (i == "export" and ok_export)}


def signature(custom: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(steps(custom), sort_keys=True, default=str).encode()).hexdigest()[:12]


def code(custom: dict[str, Any], model: str | None, platform: str | None) -> str:
    """The piece of adapters.PROFILES to paste in."""
    st = steps(custom)
    slug = re.sub(r"[^a-z0-9]+", "_", f"{platform or 'custom'} {model or ''}".lower()).strip("_")[:40]
    first = next((p for i in NEEDED for p, _k, _v in st.get(i, [])), "")
    match = first.split(r"\..*", 1)[-1].rstrip("$") if first else ""
    lines = [f'    "{slug}": {{',
             f'        "name": {json.dumps(f"{model or platform or slug} ({platform})" if platform else (model or slug), ensure_ascii=False)},']
    if platform:
        lines.append(f'        "platform": {json.dumps(platform)},')
    lines.append(f'        "match": r"{match}",')
    if model:  # (only this model: a shared profile never takes over another inverter's)
        lines.append(f'        "models": r"{re.escape(model)}",')
    for i in INTENTS:
        if st.get(i):
            items = ", ".join(f'(r"{p}", {k!r}, {v!r})' for p, k, v in st[i])  # (Python literals: None, not null)
            lines.append(f'        "{i}": [{items}],')
    lines.append("    },")
    return "\n".join(lines)


def note(custom: dict[str, Any], model: str | None, platform: str | None, lang: str,
         results: list[dict[str, Any]] | None = None) -> str:
    return (f"🧩 Shared profile – passed the self-test on a real system (normal, hold, charge).\n"
            f"Model: {model or '?'} · integration: {platform or '?'} · language: {lang or '?'}\n\n"
            "Check the patterns before adding it (a short one like `.*work_mode$` also matches `backup_work_mode`), "
            "paste into adapters.PROFILES after the built-in ones, then run the tests:\n\n"
            "```python\n" + code(tested(custom, results or []), model, platform) + "\n```")
