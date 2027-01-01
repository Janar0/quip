"""Tests for progressive contextual tooling, fast Tavily search, and streaming tool results."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest

from quip.core.config import set_setting
from quip.models.chat import Message
from quip.providers.openrouter import StreamChunk, ToolCallDelta
from quip.services import search as search_service
from quip.services import skill_store
from quip.services.completion.preparation import prepare_prompt
from quip.services.completion.prompt import PromptBuilder
from quip.services.completion.stream import StreamOrchestrator
from quip.services.tools import SEARCH_TOOLS


def _seed_all_skills(monkeypatch):
    def _sk(sid, category="tool", enabled=True):
        return SimpleNamespace(
            id=sid,
            name=sid,
            description=f"{sid} desc",
            category=category,
            type="content",
            enabled=enabled,
            is_builtin=True,
            is_internal=False,
            prompt_instructions=f"Instructions for {sid}",
            data_schema=None,
            settings={},
            settings_schema=[],
        )

    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "web_search": _sk("web_search"),
            "fast_search": _sk("fast_search"),
            "sandbox": _sk("sandbox"),
            "image_generation": _sk("image_generation"),
            "music_generation": _sk("music_generation"),
            "weather": _sk("weather", category="widget"),
        },
    )


def test_ordinary_turn_uses_lean_progressive_tools_and_never_nudges_load_skill_for_web_search(monkeypatch):
    _seed_all_skills(monkeypatch)

    # web_search schema must not tell the model to waste a roundtrip calling load_skill('web_search').
    ws_desc = SEARCH_TOOLS[0]["function"]["description"]
    assert "load_skill" not in ws_desc

    # Ordinary turn: only web_search, use_widget, and load_skill (3 tools instead of 12).
    tools = PromptBuilder.build_tools(
        tool_gating_enabled=False,
        loaded_skills=set(),
        search_mode=False,
        search_enabled=True,
        sandbox_available=True,
    )
    names = {t["function"]["name"] for t in tools}
    assert names == {"web_search", "use_widget", "load_skill"}

    # System prompt does not list web_search in Available skills when already directly provided.
    prompt = PromptBuilder.build(
        tool_gating_enabled=False,
        locale="ru",
        location=None,
        search_enabled=True,
        search_mode=False,
        sandbox_available=True,
    )
    assert "- `web_search` —" not in prompt


def test_contextual_tools_appear_only_when_needed(monkeypatch):
    _seed_all_skills(monkeypatch)

    # Message with URL injects read_url on Round 1.
    url_tools = PromptBuilder.build_tools(
        tool_gating_enabled=False,
        loaded_skills=set(),
        search_mode=False,
        search_enabled=True,
        sandbox_available=True,
        has_urls=True,
    )
    assert "read_url" in {t["function"]["name"] for t in url_tools}

    # Post-search turn unlocks read_url automatically.
    post_search_tools = PromptBuilder.build_tools(
        tool_gating_enabled=False,
        loaded_skills=set(),
        search_mode=False,
        search_enabled=True,
        sandbox_available=True,
        search_used=True,
    )
    assert "read_url" in {t["function"]["name"] for t in post_search_tools}

    # Document image refs unlock get_document_image; attachments unlock sandbox tools.
    doc_tools = PromptBuilder.build_tools(
        tool_gating_enabled=False,
        loaded_skills=set(),
        search_mode=False,
        search_enabled=True,
        sandbox_available=True,
        has_attachments=True,
        has_doc_images=True,
    )
    doc_names = {t["function"]["name"] for t in doc_tools}
    assert "get_document_image" in doc_names
    assert "sandbox_execute" in doc_names
    assert "generate_image" not in doc_names

    # Explicit load_skill unlocks image_generation / music_generation / sandbox.
    unlocked = PromptBuilder.build_tools(
        tool_gating_enabled=False,
        loaded_skills={"image_generation", "music_generation", "sandbox"},
        search_mode=False,
        search_enabled=True,
        sandbox_available=True,
    )
    assert {"generate_image", "generate_music", "sandbox_execute"} <= {t["function"]["name"] for t in unlocked}


@pytest.mark.asyncio
async def test_prepare_prompt_detects_url_attachment_and_doc_image_signals(monkeypatch, db_session):
    _seed_all_skills(monkeypatch)
    set_setting("openrouter_api_key", "sk-test")
    set_setting("search_enabled", "true")
    set_setting("rag_enabled", "false")

    request = SimpleNamespace(headers={}, client=None)
    user = SimpleNamespace(id=uuid4(), settings={})
    chat = SimpleNamespace(id=uuid4(), workspace_id=None)
    workspace = SimpleNamespace(instructions="")

    plain = await prepare_prompt(
        chain=[Message(role="user", content="погода в москве")],
        file_path_map={},
        model="google/gemini-2.0-flash-001",
        search_mode=False,
        query="погода в москве",
        request=request,
        user=user,
        chat=chat,
        workspace=workspace,
        db=db_session,
    )
    assert plain.has_urls is False
    assert plain.has_attachments is False
    assert plain.has_doc_images is False

    with_url = await prepare_prompt(
        chain=[Message(role="user", content="Почитай https://example.com/article и перескажи [image: img_1]")],
        file_path_map={"f1": "/tmp/a.pdf"},
        model="google/gemini-2.0-flash-001",
        search_mode=False,
        query="Почитай https://example.com/article и перескажи [image: img_1]",
        request=request,
        user=user,
        chat=chat,
        workspace=workspace,
        db=db_session,
    )
    assert with_url.has_urls is True
    assert with_url.has_attachments is True
    assert with_url.has_doc_images is True


@pytest.mark.asyncio
async def test_tavily_search_disables_slow_image_descriptions_and_uses_basic_depth(monkeypatch):
    _seed_all_skills(monkeypatch)
    skill_store._skills_cache["web_search"].settings = {"provider": "tavily", "tavily_api_key": "tvly-test"}
    search_service._search_cache.clear()
    captured: dict = {}

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            captured.update(kwargs["json"])
            req = httpx.Request("POST", url)
            return httpx.Response(
                200,
                json={"results": [{"title": "T", "url": "https://example.test", "content": "ok"}], "images": []},
                request=req,
            )

    with patch.object(search_service.httpx, "AsyncClient", return_value=_FakeClient()):
        res = await search_service.web_search("moscow weather fast")

    assert res.status == "success"
    assert captured["include_image_descriptions"] is False
    assert captured["search_depth"] == "basic"
    assert captured["include_images"] is False

    # Opt-in include_images=True fetches images and filters junk icons/avatars.
    class _FakeImageClient(_FakeClient):
        async def post(self, url, **kwargs):
            captured.update(kwargs["json"])
            req = httpx.Request("POST", url)
            return httpx.Response(
                200,
                json={
                    "results": [{"title": "T", "url": "https://example.test", "content": "ok"}],
                    "images": [
                        "https://pbs.twimg.com/profile_images/123/avatar.jpg",
                        "https://example.test/favicon.ico",
                        "https://example.test/logo.svg",
                        "https://photos.example.test/moscow-winter.jpg",
                    ],
                },
                request=req,
            )

    with patch.object(search_service.httpx, "AsyncClient", return_value=_FakeImageClient()):
        res_img = await search_service.web_search("moscow winter photos", include_images=True)

    assert captured["include_images"] is True
    assert [img.img_src for img in res_img.images] == ["https://photos.example.test/moscow-winter.jpg"]


@pytest.mark.asyncio
async def test_stream_orchestrator_unlocks_read_url_after_web_search_and_streams_faster_tool_first(monkeypatch):
    _seed_all_skills(monkeypatch)
    seen_tool_lists: list[set[str]] = []

    async def fake_stream_completion(*, messages, model, api_key, tools, **kwargs):
        seen_tool_lists.append({t["function"]["name"] for t in tools})
        if len(seen_tool_lists) == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0, id="tc-slow", function_name="web_search", function_arguments='{"query":"slow query"}'
                    ),
                    ToolCallDelta(
                        index=1, id="tc-fast", function_name="web_search", function_arguments='{"query":"fast query"}'
                    ),
                ]
            )
            yield StreamChunk(finish_reason="tool_calls")
        else:
            yield StreamChunk(content="Готово [1].")
            yield StreamChunk(finish_reason="stop")

    async def fake_run_tool_call(tc, **kwargs):
        args = json.loads(tc.function_arguments)
        if args["query"] == "slow query":
            await asyncio.sleep(0.08)
            return json.dumps(
                {
                    "status": "success",
                    "results": [{"title": "Slow", "url": "https://slow.test", "snippet": "s", "content": ""}],
                    "images": [],
                }
            )
        await asyncio.sleep(0.005)
        return json.dumps(
            {
                "status": "success",
                "results": [{"title": "Fast", "url": "https://fast.test", "snippet": "f", "content": ""}],
                "images": [],
            }
        )

    orch = StreamOrchestrator(
        messages=[{"role": "user", "content": "погода в москве"}],
        model="google/gemini-2.0-flash-001",
        base_url="",
        api_key="sk-test",
        tool_gating_enabled=False,
        search_enabled=True,
        search_mode=False,
        sandbox_available=True,
        loaded_skills=set(),
    )

    emitted_tool_result_ids: list[str] = []
    with (
        patch("quip.services.completion.stream.openrouter.stream_completion", side_effect=fake_stream_completion),
        patch("quip.services.completion.tool_executor.run_tool_call", side_effect=fake_run_tool_call),
    ):
        async for frame in orch.run(chat_id="chat-1", user_id=uuid4(), max_rounds=4):
            if frame.startswith("event: tool_result\n"):
                data_line = next(ln[6:] for ln in frame.splitlines() if ln.startswith("data: "))
                emitted_tool_result_ids.append(json.loads(data_line)["id"])

    # Round 1 had no read_url; Round 2 unlocked read_url automatically right after web_search!
    assert "read_url" not in seen_tool_lists[0]
    assert "read_url" in seen_tool_lists[1]
    # Fast tool result streamed BEFORE slow tool result!
    assert emitted_tool_result_ids == ["tc-fast", "tc-slow"]
    # Provider history preserved deterministic tool_call_id order matching assistant tool_calls!
    tool_msgs = [m["tool_call_id"] for m in orch.messages if m.get("role") == "tool"]
    assert tool_msgs == ["tc-slow", "tc-fast"]
