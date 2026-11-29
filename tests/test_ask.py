"""Ask Energy Pilot: an AI Task in Home Assistant answers (text only - it can't switch anything), never without one."""

import asyncio
from datetime import datetime, timezone

from energy_pilot import ask


def st(*items):
    return {e: {"state": "2026-11-28", "attributes": {"friendly_name": n, "supported_features": f}} for e, n, f in items}


def test_the_ai_task_named_for_energy_else_the_first_else_none():
    assert ask.agent(st(("ai_task.google", "Google AI Task", 1), ("ai_task.google_energi", "Google AI Task energi", 1))) == \
        ("ai_task.google_energi", "Google AI Task energi")
    assert ask.agent(st(("ai_task.madplan", "Madplan", 1))) == ("ai_task.madplan", "Madplan")
    assert ask.agent(st(("ai_task.pictures", "Pictures only", 4))) is None  # can't write text
    assert ask.agent({}) is None


class HA:
    def __init__(self):
        self.states = st(("ai_task.google_energi", "Google AI Task energi", 1))
        self.calls = []

    async def command(self, msg, timeout=60):
        self.calls.append((msg["domain"], msg["service"], msg["service_data"], msg["return_response"]))
        return {"response": {"conversation_id": "x", "data": "Fordi strømmen er dyr nu."}}


def test_the_question_goes_with_the_facts_and_the_answer_comes_back():
    ha = HA()
    now = datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc)
    view = {"decision": {"text": "Gemmer strømmen til senere", "key": "FREE_HOLD", "target": 94, "saving": 44},
            "flow": {"soc": 94}, "price": {"now": 2.19}, "battery_eff": 88,
            "plan": {"hours": [{"t": "2026-11-29T17:00:00+00:00", "price": 3.65, "soc": 63, "action": "discharge"}]}}
    res = asyncio.run(ask.answer(ha, "hvorfor lader den ikke?", view, now, "da"))
    assert res == {"answer": "Fordi strømmen er dyr nu.", "by": "Google AI Task energi"}
    domain, service, data, response = ha.calls[-1]
    assert (domain, service, response) == ("ai_task", "generate_data", True) and data["entity_id"] == "ai_task.google_energi"
    assert "Danish" in data["instructions"] and "Gemmer strømmen" in data["instructions"] and "discharge" in data["instructions"]
