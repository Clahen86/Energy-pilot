"""Ask Energy Pilot in your own words - answered by the AI already set up in Home Assistant.

No API key and no AI of its own: the question goes to one of Home Assistant's AI Tasks (ai_task.generate_data - Google
Gemini, OpenAI, a local Ollama …). An AI Task only writes text: unlike a conversation agent with Assist turned on, it
has no tools to switch anything in the house, so a question can never turn something on. The one named for energy is
used first ("Google AI Task energi"), else the first there is. Without an AI Task the box isn't shown at all.

What Energy Pilot knows right now goes with the question (the decision and why, the battery, the prices and the plan
ahead, what it saved), so the AI answers about this house. With an AI in the cloud, that leaves the house - the box
says which AI answers.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

LANGS = {"da": "Danish", "en": "English", "de": "German", "fr": "French", "nl": "Dutch", "sv": "Swedish", "nb": "Norwegian", "it": "Italian", "pl": "Polish"}
GENERATE_DATA = 1  # AITaskEntityFeature.GENERATE_DATA


def agent(states: dict[str, Any]) -> tuple[str, str] | None:
    """(entity, name) of the AI Task to ask: one named for energy first, else the first that writes text."""
    found = [(e, str((s.get("attributes") or {}).get("friendly_name") or e)) for e, s in sorted(states.items())
             if e.startswith("ai_task.") and s.get("state") != "unavailable"
             and int((s.get("attributes") or {}).get("supported_features") or 0) & GENERATE_DATA]
    if not found:
        return None
    return next((f for f in found if re.search(r"energ|strøm|strom|power", f"{f[0]} {f[1]}", re.I)), found[0])


def _hours(plan: dict[str, Any], now: datetime) -> list[str]:
    out = []
    for h in plan.get("hours") or []:
        try:
            t = datetime.fromisoformat(h["t"])
        except (KeyError, TypeError, ValueError):
            continue
        if t < now.replace(minute=0, second=0, microsecond=0) or h.get("action") is None:
            continue
        out.append(f"{t:%a %H}:00 price {h.get('price')} sun {h.get('sun')} kWh battery {h.get('soc')} % {h.get('action')}")
        if len(out) >= 30:
            break
    return out


def facts(view: dict[str, Any], now: datetime) -> str:
    """What Energy Pilot knows now, short - for the AI to answer from."""
    d = view.get("decision") or {}
    f = view.get("flow") or {}
    led = view.get("ledger") or {}
    parts = [
        f"Now {now:%A %H:%M}. Currency {view.get('currency') or ''}.",
        f"Decision: {d.get('text')} ({d.get('key')}). Battery target {d.get('target')} %. The plan saves about {d.get('saving')} the next hours.",
        f"Battery level {f.get('soc')} %, battery power {f.get('battery')} W, sun {f.get('pv')} W, house {f.get('house')} W, grid {f.get('grid')} W.",
        f"Price now {(view.get('price') or {}).get('now')}. Battery efficiency counted {view.get('battery_eff')} %.",
        f"{led.get('stored_kwh')} kWh in the battery cost {led.get('avg_cost')} per kWh; the battery saved today {led.get('today')}, this month {led.get('month')}.",
        "Plan, hour by hour (action: charge_grid = charging from the grid, discharge = the battery covers the house, hold = kept for later, export = selling):",
        *_hours(view.get("plan") or {}, now),
    ]
    return "\n".join(p for p in parts if p)


def prompt(question: str, view: dict[str, Any], now: datetime, lang: str) -> str:
    return (f"You are the helper in Energy Pilot, the app that plans this home's battery, solar and car charging. "
            f"Answer in {LANGS.get(lang, 'English')}, short and plain (at most 3 sentences), from the facts below. "
            f"If the facts don't tell, say so.\n\nFacts:\n{facts(view, now)}\n\nQuestion: {question.strip()[:500]}")


async def answer(ha: Any, question: str, view: dict[str, Any], now: datetime, lang: str) -> dict[str, Any]:
    ai = agent(ha.states)
    if not ai:
        return {"error": "no_ai"}
    # entity_id is one of the action's own fields here (a text), not a target - so not through ha.call_service
    res = await ha.command({"type": "call_service", "domain": "ai_task", "service": "generate_data", "return_response": True,
                            "service_data": {"task_name": "Energy Pilot question", "entity_id": ai[0],
                                             "instructions": prompt(question, view, now, lang)}}, timeout=170)
    data = (res or {}).get("response", res) if isinstance(res, dict) else None
    text = (data or {}).get("data") if isinstance(data, dict) else None
    return {"answer": str(text or "").strip(), "by": ai[1]}
