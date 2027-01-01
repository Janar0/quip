"""Tests for ad-hoc custom widgets, prompt/tool metadata, and Telegram widget fallbacks."""

import json
from unittest.mock import AsyncMock

import pytest

from quip.services.completion.prompt import PromptBuilder
from quip.services.telegram_widgets import widget_to_markdown
from quip.services.tools import WIDGET_TOOL, execute_tool_call


@pytest.mark.asyncio
async def test_use_widget_custom_succeeds_and_preserves_code_newlines():
    payload = {
        "name": "custom",
        "data": {
            "title": "  BMI Calc  ",
            "html": "<div>Hi</div>",
            "css": ".x{color:red}",
            "js": 'const a=1;\nconst b="x\\ny";',
        },
    }
    raw = await execute_tool_call(
        AsyncMock(),
        None,
        "chat-1",
        "use_widget",
        json.dumps(payload),
    )
    parsed = json.loads(raw)

    assert parsed["widget"] is True
    assert parsed["template"] == "custom"
    assert parsed["data"] == {
        "title": "BMI Calc",
        "html": "<div>Hi</div>",
        "css": ".x{color:red}",
        "js": 'const a=1;\nconst b="x\\ny";',
    }

    long_title_raw = await execute_tool_call(
        AsyncMock(),
        None,
        "chat-1",
        "use_widget",
        json.dumps({"name": "custom", "data": {"title": "  " + "T" * 150 + "  ", "html": "<p>ok</p>"}}),
    )
    long_title_parsed = json.loads(long_title_raw)
    assert long_title_parsed["widget"] is True
    assert len(long_title_parsed["data"]["title"]) == 120

    assert "custom" in WIDGET_TOOL["function"]["description"]
    assert "--quip-bg" in WIDGET_TOOL["function"]["description"]
    prompt = PromptBuilder.build(
        tool_gating_enabled=False,
        locale="en",
        location=None,
        search_enabled=True,
        search_mode=False,
        sandbox_available=False,
    )
    assert 'use_widget(name="custom"' in prompt


@pytest.mark.asyncio
async def test_use_widget_custom_rejects_empty_html_and_oversized_payload():
    invalid_cases = [
        {"name": 123, "data": {"html": "<div>ok</div>"}},
        {"name": "custom"},
        {"name": "custom", "data": "not-a-dict"},
        {"name": "custom", "data": {}},
        {"name": "custom", "data": {"html": ""}},
        {"name": "custom", "data": {"html": "   \n\t  "}},
        {"name": "custom", "data": {"html": 42}},
        {"name": "custom", "data": {"html": "<div>ok</div>", "title": 123}},
        {"name": "custom", "data": {"html": "<div>ok</div>", "css": [".a"]}},
        {"name": "custom", "data": {"html": "<div>ok</div>", "js": {"code": "1"}}},
        {"name": "custom", "data": {"html": "a" * 40_000, "css": "b" * 20_000, "js": "c" * 4_001}},
    ]
    for case in invalid_cases:
        raw = await execute_tool_call(
            AsyncMock(),
            None,
            "chat-1",
            "use_widget",
            json.dumps(case),
        )
        parsed = json.loads(raw)
        assert parsed.get("error"), f"expected error for {case}"
        assert "widget" not in parsed

    boundary_raw = await execute_tool_call(
        AsyncMock(),
        None,
        "chat-1",
        "use_widget",
        json.dumps({"name": "custom", "data": {"html": "a" * 64_000}}),
    )
    boundary = json.loads(boundary_raw)
    assert boundary["widget"] is True
    assert len(boundary["data"]["html"]) == 64_000


def test_telegram_widgets_formats_custom_safely_and_new_builtin_widgets():
    custom = widget_to_markdown(
        "custom",
        {
            "title": "Calc",
            "html": "<div>" + "x" * 5000 + "</div>",
            "css": ".secret{color:red}",
            "js": "alert(1)",
        },
    )
    assert "Calc" in custom
    assert "веб-версии QUIP" in custom
    assert "<div>" not in custom
    assert ".secret" not in custom
    assert "alert(1)" not in custom
    assert "```json" not in custom
    assert len(custom) < 300

    custom_untitled = widget_to_markdown("custom", {"html": "<p>Hidden</p>"})
    assert "веб-версии QUIP" in custom_untitled
    assert "<p>" not in custom_untitled

    entity = widget_to_markdown(
        "entity",
        {
            "title": "Python",
            "subtitle": "Programming language",
            "category": "Tech",
            "description": "General-purpose language.",
            "facts": [{"label": "Creator", "value": "Guido van Rossum"}],
            "links": [
                {"label": "Docs", "url": "https://docs.python.org/3/"},
                {"label": "Bad", "url": "javascript:alert(1)"},
            ],
        },
    )
    assert "Python" in entity
    assert "Creator" in entity
    assert "Guido van Rossum" in entity
    assert "[Docs](https://docs.python.org/3/)" in entity
    assert "javascript:" not in entity
    assert "```json" not in entity

    comparison = widget_to_markdown(
        "comparison",
        {
            "title": "Editors",
            "subtitle": "Quick pick",
            "items": [
                {
                    "name": "Alpha",
                    "badge": "Best value",
                    "price": "$10",
                    "score": "9/10",
                    "pros": ["Fast"],
                    "cons": ["Small ecosystem"],
                    "specs": [{"label": "OS", "value": "Cross-platform"}],
                },
                {"name": "Beta", "price": "$20", "score": "8/10"},
            ],
            "verdict": "Pick Alpha for speed.",
        },
    )
    assert "Editors" in comparison
    assert "Alpha" in comparison
    assert "Fast" in comparison
    assert "Small ecosystem" in comparison
    assert "Pick Alpha for speed." in comparison
    assert "```json" not in comparison

    finance = widget_to_markdown(
        "finance",
        {
            "symbol": "AAPL",
            "name": "Apple Inc.",
            "price": 215.4,
            "currency": "USD",
            "change": "+3.20",
            "change_percent": "+1.51%",
            "direction": "up",
            "period": "1D",
            "series": [210.1, 211.2, 215.4],
            "metrics": [{"label": "Market Cap", "value": "3.2T"}],
            "updated_at": "2027-01-01",
        },
    )
    assert "AAPL" in finance
    assert "215.4" in finance
    assert "Market Cap" in finance
    assert "210.1" not in finance
    assert "```json" not in finance

    timeline = widget_to_markdown(
        "timeline",
        {
            "title": "Launch Plan",
            "events": [
                {"date": "Q1", "title": "Spec", "status": "done"},
                {"date": "Q2", "title": "Build", "description": "Core work", "status": "active"},
                {"date": "Q3", "title": "Ship", "status": "upcoming"},
            ],
        },
    )
    assert "Launch Plan" in timeline
    assert "Q1" in timeline and "Spec" in timeline
    assert "Core work" in timeline
    assert "Q3" in timeline and "Ship" in timeline
    assert "```json" not in timeline

    checklist = widget_to_markdown(
        "checklist",
        {
            "title": "Release Checklist",
            "description": "Before deploying",
            "items": [
                {"label": "Run tests", "checked": True, "priority": "high"},
                {"label": "Update docs", "detail": "Changelog", "checked": False, "priority": "low"},
            ],
        },
    )
    assert "Release Checklist" in checklist
    assert "☑" in checklist and "Run tests" in checklist
    assert "☐" in checklist and "Update docs" in checklist
    assert "Changelog" in checklist
    assert "```json" not in checklist
