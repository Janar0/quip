"""Tests for dynamic max_tokens resolution, truncated tool-call recovery, multimodal history sizing, and model policy."""

import json
import time
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from quip.core.config import set_setting
from quip.providers import ollama, openrouter
from quip.providers.types import StreamChunk, ToolCallDelta
from quip.routers import models as models_router
from quip.services.completion.preparation import (
    _estimate_message_tokens,
    _truncate_history,
    resolve_max_tokens,
    validate_model_whitelist,
)
from quip.services.completion.stream import StreamOrchestrator
from quip.services.research import _stream_loop


def _parse_sse(frames: list[str]) -> list[tuple[str, dict]]:
    events = []
    for frame in frames:
        ev = ""
        data = ""
        for line in frame.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if ev and data:
            events.append((ev, json.loads(data)))
    return events


def test_resolve_max_tokens_uses_model_cap_and_high_default():
    assert resolve_max_tokens(None, {"max_completion_tokens": 65536, "context_length": 200000}, 2000) == 32768
    assert resolve_max_tokens(None, {"max_completion_tokens": 8192, "context_length": 128000}, 2000) == 8192
    assert resolve_max_tokens(None, {"context_length": 0}, 0) == 16384
    assert resolve_max_tokens(2048, {"max_completion_tokens": 32768}, 1000) == 2048
    assert resolve_max_tokens(65536, {"max_completion_tokens": 12000, "context_length": 128000}, 1000) == 12000
    assert resolve_max_tokens(None, {"max_completion_tokens": 65536, "context_length": 16000}, 12000) == 4000


def test_provider_default_max_tokens_raised_to_16384():
    assert openrouter.DEFAULT_MAX_TOKENS == 16384
    assert ollama.DEFAULT_MAX_TOKENS == 16384
    body = openrouter.build_request_body("openai/gpt-4o", [{"role": "user", "content": "hi"}])
    assert body["max_tokens"] == 16384


@pytest.mark.asyncio
async def test_truncated_tool_call_on_length_does_not_corrupt_history_and_recovers():
    captured_payloads: list[list[dict]] = []

    def fake_provider(self, tools):
        captured_payloads.append([dict(m) for m in self.messages])
        call_index = len(captured_payloads)

        async def gen():
            if call_index == 1:
                yield StreamChunk(
                    tool_calls=[
                        ToolCallDelta(
                            index=0,
                            id="call-trunc-1",
                            function_name="sandbox_write_file",
                            function_arguments='{"path":"doc.md","content":"unterminated',
                        )
                    ]
                )
                yield StreamChunk(finish_reason="length")
            else:
                yield StreamChunk(content="Recovered by writing smaller chunks.")
                yield StreamChunk(finish_reason="stop")

        return gen()

    orchestrator = StreamOrchestrator(
        messages=[{"role": "user", "content": "Write a huge doc"}],
        model="openai/gpt-4o",
        base_url="",
        api_key="test-key",
        tool_gating_enabled=False,
        search_enabled=False,
        search_mode=False,
        sandbox_available=True,
        loaded_skills=set(),
        supports_tools=True,
        context_length=128000,
        max_tokens=16384,
    )

    with (
        patch.object(StreamOrchestrator, "_call_provider", new=fake_provider),
        patch("quip.services.completion.stream.ToolExecutor.execute", new_callable=AsyncMock) as mock_exec,
    ):
        frames = [frame async for frame in orchestrator.run(chat_id="c1", user_id="u1", max_rounds=4)]

    mock_exec.assert_not_awaited()
    assert len(captured_payloads) == 2

    events = _parse_sse(frames)
    tool_events = [(ev, data) for ev, data in events if ev in {"tool_executing", "tool_result"}]
    assert [ev for ev, _ in tool_events] == ["tool_executing", "tool_result"]
    assert tool_events[0][1]["id"] == "call-trunc-1"
    assert json.loads(tool_events[0][1]["arguments"]) == {"_truncated": True}
    assert tool_events[1][1]["id"] == "call-trunc-1"
    assert tool_events[1][1]["status"] == "error"
    assert any("Recovered" in data["text"] for ev, data in events if ev == "content")

    round_2_msgs = captured_payloads[1]
    assert not any(m.get("role") == "assistant" and m.get("tool_calls") for m in round_2_msgs)
    assert not any(m.get("role") == "tool" for m in round_2_msgs)
    recovery_msgs = [m for m in round_2_msgs if m.get("role") == "user" and "smaller chunks" in str(m.get("content"))]
    assert len(recovery_msgs) == 1


@pytest.mark.asyncio
async def test_truncated_tool_call_mixed_batch_emits_executing_and_persists_via_stream_result():
    from quip.services.completion.results import StreamResult, _parse_sse_frame

    call_index = 0

    def fake_provider(self, tools):
        nonlocal call_index
        call_index += 1
        current = call_index

        async def gen():
            if current == 1:
                yield StreamChunk(
                    tool_calls=[
                        ToolCallDelta(
                            index=0,
                            id="call-valid-1",
                            function_name="read_url",
                            function_arguments='{"url": "https://example.com"}',
                        ),
                        ToolCallDelta(
                            index=1,
                            id="call-trunc-2",
                            function_name="sandbox_write_file",
                            function_arguments='{"path":"doc.md","content":"unterminated',
                        ),
                    ]
                )
                yield StreamChunk(finish_reason="length")
            else:
                yield StreamChunk(content="Retried in smaller calls.")
                yield StreamChunk(finish_reason="stop")

        return gen()

    orchestrator = StreamOrchestrator(
        messages=[{"role": "user", "content": "Fetch and write a huge doc"}],
        model="openai/gpt-4o",
        base_url="",
        api_key="test-key",
        tool_gating_enabled=False,
        search_enabled=False,
        search_mode=False,
        sandbox_available=True,
        loaded_skills=set(),
    )

    with (
        patch.object(StreamOrchestrator, "_call_provider", new=fake_provider),
        patch("quip.services.completion.stream.ToolExecutor.execute", new_callable=AsyncMock) as mock_exec,
    ):
        frames = [frame async for frame in orchestrator.run(chat_id="c1", user_id="u1", max_rounds=3)]

    mock_exec.assert_not_awaited()
    events = _parse_sse(frames)
    tool_events = [(ev, data) for ev, data in events if ev in {"tool_executing", "tool_result"}]
    assert [(ev, data["id"]) for ev, data in tool_events] == [
        ("tool_executing", "call-valid-1"),
        ("tool_result", "call-valid-1"),
        ("tool_executing", "call-trunc-2"),
        ("tool_result", "call-trunc-2"),
    ]

    result = StreamResult()
    for frame in frames:
        ev, data = _parse_sse_frame(frame)
        result.accumulate(ev, data)

    save = AsyncMock()
    await result.persist(save, message_id="m1", chat_id="c1", user_id="u1", model="openai/gpt-4o")
    save.assert_awaited_once()
    persisted = save.call_args.kwargs["tool_executions"]
    assert len(persisted) == 2

    assert persisted[0]["id"] == "call-valid-1"
    assert persisted[0]["name"] == "read_url"
    assert persisted[0]["arguments"] == '{"url": "https://example.com"}'
    assert persisted[0]["status"] == "error"
    assert "skipped" in persisted[0]["result"]["error"].lower()

    assert persisted[1]["id"] == "call-trunc-2"
    assert persisted[1]["name"] == "sandbox_write_file"
    assert json.loads(persisted[1]["arguments"]) == {"_truncated": True}
    assert persisted[1]["status"] == "error"
    assert "truncated" in persisted[1]["result"]["error"].lower()


def test_truncate_history_counts_multimodal_list_parts():
    multimodal_msg = {
        "role": "user",
        "content": [
            {"type": "text", "text": "a" * 25000},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc"}},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,def"}},
        ],
    }
    assert _estimate_message_tokens(multimodal_msg) == (25000 // 4) + 2000

    video_msg = {
        "role": "user",
        "content": [
            {"type": "text", "text": "x" * 400},
            {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,abc"}},
        ],
    }
    assert _estimate_message_tokens(video_msg) == 100 + 4000

    history = [
        {"role": "system", "content": "sys"},
        multimodal_msg,
        {"role": "assistant", "content": "noted"},
        {"role": "user", "content": "latest question"},
    ]
    out = _truncate_history(history, {"context_length": 8192}, max_output_tokens=2048)
    assert multimodal_msg not in out
    assert out[0]["role"] == "system"
    assert out[-1]["content"] == "latest question"


def test_default_model_honors_config_setting_and_whitelist_rejects_unlisted(monkeypatch):
    monkeypatch.setitem(models_router._cache, "openrouter", (time.time(), []))
    set_setting("default_model", "anthropic/claude-sonnet-4")
    default = models_router.get_default_model()
    assert default == {
        "id": "anthropic/claude-sonnet-4",
        "name": "anthropic/claude-sonnet-4",
        "context_length": 0,
        "supports_tools": True,
    }

    cached_entry = {
        "id": "anthropic/claude-sonnet-4",
        "name": "Claude Sonnet 4",
        "context_length": 200000,
        "max_completion_tokens": 64000,
        "supports_tools": True,
    }
    monkeypatch.setitem(models_router._cache, "openrouter", (time.time(), [cached_entry]))
    assert models_router.get_default_model() == cached_entry

    set_setting("model_whitelist", '["openai/gpt-4o"]')
    validate_model_whitelist("openai/gpt-4o")
    with pytest.raises(HTTPException) as exc_info:
        validate_model_whitelist("anthropic/claude-opus-4")
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Model is not allowed by administrator policy"

    set_setting("model_whitelist", "[]")
    validate_model_whitelist("anthropic/claude-opus-4")


@pytest.mark.asyncio
async def test_models_endpoint_extracts_max_completion_tokens(client, auth_headers, monkeypatch):
    monkeypatch.setattr(models_router, "_cache", {})
    set_setting("openrouter_api_key", "test-key")
    set_setting("model_whitelist", "")
    raw_models = [
        {
            "id": "anthropic/claude-sonnet-4",
            "name": "Claude Sonnet 4",
            "context_length": 200000,
            "top_provider": {"max_completion_tokens": 65536},
            "pricing": {"prompt": "0.000003", "completion": "0.000015"},
            "supported_parameters": ["tools"],
        },
        {
            "id": "openai/no-cap",
            "name": "No Cap",
            "context_length": 128000,
            "pricing": {"prompt": "0", "completion": "0"},
        },
    ]
    with (
        patch("quip.routers.models.or_list_models", new_callable=AsyncMock, return_value=raw_models),
        patch("quip.routers.models.ollama_list_models", new_callable=AsyncMock, return_value=[]),
    ):
        res = await client.get("/api/models", headers=auth_headers)

    assert res.status_code == 200
    by_id = {m["id"]: m for m in res.json()["models"]}
    assert by_id["anthropic/claude-sonnet-4"]["max_completion_tokens"] == 65536
    assert by_id["openai/no-cap"]["max_completion_tokens"] == 0


@pytest.mark.asyncio
async def test_completion_enforces_whitelist_and_passes_max_tokens_and_20_rounds(client, auth_headers, monkeypatch):
    set_setting("openrouter_api_key", "test-key")
    set_setting("rag_enabled", "false")
    set_setting("sandbox_enabled", "false")
    set_setting("model_whitelist", '["openai/gpt-4o"]')

    denied = await client.post(
        "/api/chat/completions",
        headers=auth_headers,
        json={"model": "anthropic/claude-opus-4", "message": "Hello"},
    )
    assert denied.status_code == 403
    assert denied.json()["detail"] == "Model is not allowed by administrator policy"

    monkeypatch.setitem(
        models_router._cache,
        "openrouter",
        (
            time.time(),
            [
                {
                    "id": "openai/gpt-4o",
                    "name": "GPT-4o",
                    "context_length": 128000,
                    "max_completion_tokens": 16384,
                    "supports_tools": True,
                }
            ],
        ),
    )
    seen = {}

    async def fake_run(self, *, chat_id, user_id, max_rounds):
        seen["max_tokens"] = self.max_tokens
        seen["max_rounds"] = max_rounds
        from quip.services.streaming import sse_event

        yield sse_event("content", {"text": "ok"})
        yield sse_event("done", {})

    with (
        patch("quip.services.completion.service.StreamOrchestrator.run", new=fake_run),
        patch("quip.services.completion.service.save_assistant_message", new_callable=AsyncMock),
        patch("quip.services.completion.service.generate_chat_identity", new_callable=AsyncMock, return_value=None),
    ):
        allowed = await client.post(
            "/api/chat/completions",
            headers=auth_headers,
            json={"model": "openai/gpt-4o", "message": "Hello"},
        )
        assert allowed.status_code == 200
        assert seen == {"max_tokens": 16384, "max_rounds": 20}

        explicit = await client.post(
            "/api/chat/completions",
            headers=auth_headers,
            json={"model": "openai/gpt-4o", "message": "Short", "max_tokens": 2048},
        )
        assert explicit.status_code == 200
        assert seen == {"max_tokens": 2048, "max_rounds": 20}


@pytest.mark.asyncio
async def test_research_stream_loop_passes_resolved_max_tokens(monkeypatch):
    monkeypatch.setitem(
        models_router._cache,
        "openrouter",
        (
            time.time(),
            [
                {
                    "id": "anthropic/claude-sonnet-4",
                    "name": "Claude Sonnet 4",
                    "context_length": 200000,
                    "max_completion_tokens": 65536,
                    "supports_tools": True,
                }
            ],
        ),
    )

    class FakeSession:
        is_ollama = False
        model = "anthropic/claude-sonnet-4"
        api_key = "test-key"
        ollama_url = ""

        def ensure_can_start_call(self):
            pass

    captured = {}

    def fake_stream_completion(**kwargs):
        captured.update(kwargs)
        return object()

    with patch("quip.services.research._stream_loop.openrouter.stream_completion", new=fake_stream_completion):
        await _stream_loop._stream(FakeSession(), [{"role": "user", "content": "q"}], [])

    assert captured["max_tokens"] == 32768


@pytest.mark.asyncio
async def test_prepare_prompt_truncates_before_final_max_tokens_so_long_chat_keeps_budget(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from quip.services.completion.preparation import prepare_prompt

    set_setting("openrouter_api_key", "test-key")
    set_setting("model_whitelist", "")
    set_setting("search_enabled", "false")
    set_setting("tool_gating_enabled", "false")
    monkeypatch.setitem(
        models_router._cache,
        "openrouter",
        (
            time.time(),
            [
                {
                    "id": "openai/gpt-128k",
                    "name": "GPT 128k",
                    "context_length": 128000,
                    "max_completion_tokens": 65536,
                    "supports_tools": True,
                }
            ],
        ),
    )

    # 135k tokens pre-truncation (three 45k-token old turns + latest short user turn)
    chain = [
        SimpleNamespace(role="user", content="a" * 180000, meta=None, tool_calls=None),
        SimpleNamespace(role="assistant", content="b" * 180000, meta=None, tool_calls=None),
        SimpleNamespace(role="user", content="c" * 180000, meta=None, tool_calls=None),
        SimpleNamespace(role="user", content="latest question", meta=None, tool_calls=None),
    ]
    user = SimpleNamespace(id=uuid4(), name="Test", email="t@example.com")
    chat = SimpleNamespace(id=uuid4(), workspace_id=uuid4())
    workspace = SimpleNamespace(instructions="")
    fake_request = SimpleNamespace(headers={})

    with (
        patch("quip.services.completion.preparation.PromptBuilder.resolve_runtime_context", return_value=("en", "")),
        patch("quip.services.completion.preparation.PromptBuilder.build", return_value="sys"),
        patch(
            "quip.services.completion.preparation.PromptBuilder.inject_rag", new_callable=AsyncMock, return_value="sys"
        ),
    ):
        prepared = await prepare_prompt(
            chain=chain,
            file_path_map={},
            model="openai/gpt-128k",
            search_mode=False,
            query="latest question",
            request=fake_request,
            user=user,
            chat=chat,
            workspace=workspace,
            db=AsyncMock(),
        )

    assert prepared.max_tokens == 32768
    total_tokens = sum(_estimate_message_tokens(m) for m in prepared.history)
    assert total_tokens <= 128000 - 32768
    assert prepared.history[0]["role"] == "system"
    assert prepared.history[-1]["content"] == "latest question"


@pytest.mark.asyncio
async def test_research_stream_loop_respects_prompt_headroom_on_small_context_model(monkeypatch):
    monkeypatch.setitem(
        models_router._cache,
        "openrouter",
        (
            time.time(),
            [
                {
                    "id": "openai/small-16k",
                    "name": "Small 16k",
                    "context_length": 16384,
                    "max_completion_tokens": 0,
                    "supports_tools": True,
                }
            ],
        ),
    )

    class FakeSession:
        is_ollama = False
        model = "openai/small-16k"
        api_key = "test-key"
        ollama_url = ""

        def ensure_can_start_call(self):
            pass

    captured = {}

    def fake_stream_completion(**kwargs):
        captured.update(kwargs)
        return object()

    prompt_messages = [{"role": "user", "content": "x" * 24000}]  # 6000 estimated tokens
    with patch("quip.services.research._stream_loop.openrouter.stream_completion", new=fake_stream_completion):
        await _stream_loop._stream(FakeSession(), prompt_messages, [])

    assert captured["max_tokens"] == 16384 - 6000
