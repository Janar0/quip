"""Tests for the 5 new built-in widgets (entity, comparison, finance, timeline, checklist)."""

import json
from unittest.mock import AsyncMock

import pytest

from quip.core.skill_registry import discover_skills
from quip.models.skill import Skill
from quip.services import skill_store
from quip.services.tools import execute_tool_call

ALL_11_WIDGET_IDS = (
    "weather",
    "sports",
    "converter",
    "places",
    "poll",
    "recipe",
    "entity",
    "comparison",
    "finance",
    "timeline",
    "checklist",
)

NEW_5_WIDGET_PAYLOADS = {
    "entity": {
        "title": "Python",
        "subtitle": "Programming language",
        "category": "Technology",
        "image": "https://example.com/python.png",
        "description": "High-level, general-purpose programming language.",
        "facts": [{"label": "Creator", "value": "Guido van Rossum"}],
        "links": [{"label": "Docs", "url": "https://docs.python.org/3/"}],
    },
    "comparison": {
        "title": "Editors",
        "subtitle": "Side-by-side",
        "items": [
            {
                "name": "Alpha",
                "subtitle": "Fast editor",
                "badge": "Best Value",
                "price": "$10",
                "score": "9/10",
                "pros": ["Fast startup"],
                "cons": ["Fewer plugins"],
                "specs": [{"label": "License", "value": "MIT"}],
            },
            {
                "name": "Beta",
                "price": "$20",
                "score": "8/10",
                "pros": ["Large ecosystem"],
                "cons": ["Heavier memory"],
                "specs": [{"label": "License", "value": "Proprietary"}],
            },
        ],
        "verdict": "Pick Alpha for speed.",
    },
    "finance": {
        "symbol": "AAPL",
        "name": "Apple Inc.",
        "price": 215.4,
        "currency": "USD",
        "change": "+3.20",
        "change_percent": "+1.51%",
        "direction": "up",
        "period": "1D",
        "series": [210.1, 211.8, 213.0, 215.4],
        "metrics": [{"label": "Market Cap", "value": "3.2T"}],
        "updated_at": "2027-01-01 12:00 UTC",
    },
    "timeline": {
        "title": "Launch Roadmap",
        "subtitle": "2027 milestones",
        "events": [
            {"date": "Q1", "title": "Spec", "description": "Design complete", "status": "done"},
            {"date": "Q2", "title": "Build", "description": "Implementation", "status": "active"},
            {"date": "Q3", "title": "Ship", "status": "upcoming"},
        ],
    },
    "checklist": {
        "title": "Release Checklist",
        "description": "Before deploying",
        "items": [
            {
                "id": "tests",
                "label": "Run tests",
                "detail": "Backend and frontend",
                "checked": True,
                "priority": "high",
            },
            {"id": "docs", "label": "Update docs", "checked": False, "priority": "medium"},
            {"id": "tag", "label": "Tag release", "checked": False, "priority": "low"},
        ],
    },
}


def test_discover_skills_registers_all_11_builtin_widgets():
    discovered = discover_skills()
    by_id = {skill["id"]: skill for skill in discovered}

    for wid in ALL_11_WIDGET_IDS:
        assert wid in by_id, f"Missing built-in widget skill: {wid}"
        skill = by_id[wid]
        assert skill["category"] == "widget"
        assert skill["enabled"] is True
        assert skill["is_builtin"] is True
        assert skill["is_internal"] is False


@pytest.mark.asyncio
async def test_execute_tool_call_supports_all_5_new_widgets(monkeypatch):
    discovered = discover_skills()
    cache = {}
    for entry in discovered:
        fields = {k: v for k, v in entry.items() if not k.startswith("_")}
        cache[entry["id"]] = Skill(**fields)
    monkeypatch.setattr(skill_store, "_skills_cache", cache)

    for widget_name, payload in NEW_5_WIDGET_PAYLOADS.items():
        raw = await execute_tool_call(
            AsyncMock(),
            None,
            "chat-1",
            "use_widget",
            json.dumps({"name": widget_name, "data": payload}),
        )
        parsed = json.loads(raw)
        assert parsed["widget"] is True, f"{widget_name} failed: {parsed}"
        assert parsed["template"] == widget_name
        assert parsed["data"] == payload
