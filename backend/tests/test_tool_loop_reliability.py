"""Reliability tests for tool visibility, cross-turn tool context, document images, and provider tool loops."""

import base64
import json
from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest

from quip.core.config import set_setting
from quip.models.chat import Message
from quip.models.file import DocumentImage, File
from quip.models.user import User
from quip.providers import ollama, openrouter
from quip.providers.types import StreamChunk, ToolCallDelta, UsageInfo
from quip.services import skill_store
from quip.services.completion.preparation import (
    _build_history_dicts,
    format_tool_history_summary,
    prepare_prompt,
)
from quip.services.completion.prompt import PromptBuilder
from quip.services.completion.results import StreamResult
from quip.services.completion.stream import StreamOrchestrator
from quip.services.tools import execute_tool_call


def _fake_skill(
    skill_id: str,
    *,
    category: str = "tool",
    enabled: bool = True,
    is_internal: bool = False,
    is_builtin: bool = True,
    description: str | None = None,
    prompt_instructions: str = "instructions",
):
    return SimpleNamespace(
        id=skill_id,
        name=skill_id,
        description=description or f"Skill {skill_id}",
        category=category,
        type="content",
        enabled=enabled,
        is_internal=is_internal,
        is_builtin=is_builtin,
        prompt_instructions=prompt_instructions,
        data_schema=None,
        settings={},
        settings_schema=[],
    )


def _seed_skills(monkeypatch, skills: list):
    cache = {sk.id: sk for sk in skills}
    monkeypatch.setattr(skill_store, "_skills_cache", cache)
    return cache


def _parse_sse(frames: list[str]) -> list[tuple[str, dict]]:
    parsed = []
    for frame in frames:
        ev = ""
        data = ""
        for line in frame.strip().splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if ev:
            parsed.append((ev, json.loads(data) if data else {}))
    return parsed


def _make_png(width: int = 20, height: int = 20) -> bytes:
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (width, height), "blue").save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_tool_gating_defaults_false_and_search_disabled_blocks_load_and_exec(
    client, auth_headers, monkeypatch, db_session
):
    _seed_skills(
        monkeypatch,
        [
            _fake_skill("web_search", enabled=True),
            _fake_skill("fast_search", enabled=True),
            _fake_skill("sandbox", enabled=True),
            _fake_skill("image_generation", enabled=True),
            _fake_skill("music_generation", enabled=True),
            _fake_skill("deep_research_coordinator", enabled=True, is_internal=True),
            _fake_skill("custom_admin_tool", category="tool", enabled=True, is_builtin=False),
        ],
    )
    set_setting("openrouter_api_key", "test-key")
    set_setting("search_enabled", "true")
    set_setting("rag_enabled", "false")

    # Default tool_gating_enabled is False via /api/models/features and prepare_prompt.
    features_res = await client.get("/api/models/features", headers=auth_headers)
    assert features_res.status_code == 200
    assert features_res.json()["tool_gating_enabled"] is False

    request = SimpleNamespace(headers={}, client=None)
    user = SimpleNamespace(id=uuid4(), settings={})
    chat = SimpleNamespace(id=uuid4(), workspace_id=None)
    workspace = SimpleNamespace(instructions="")
    prepared = await prepare_prompt(
        chain=[Message(role="user", content="hello")],
        file_path_map={},
        model="google/gemini-2.0-flash-001",
        search_mode=False,
        query="hello",
        request=request,
        user=user,
        chat=chat,
        workspace=workspace,
        db=db_session,
    )
    assert prepared.tool_gating_enabled is False

    tools = PromptBuilder.build_tools(
        tool_gating_enabled=prepared.tool_gating_enabled,
        loaded_skills=set(),
        search_mode=False,
        search_enabled=True,
        sandbox_available=True,
    )
    tool_names = {t["function"]["name"] for t in tools}
    assert {"web_search", "sandbox_execute", "generate_image", "generate_music"} <= tool_names

    # With search_enabled=False, load_skill("web_search") and web_search execution both return error JSON.
    set_setting("search_enabled", "false")
    loaded = set()
    load_ws = json.loads(
        await execute_tool_call(
            None, None, "chat-1", "load_skill", json.dumps({"name": "web_search"}), loaded_skills=loaded
        )
    )
    assert "error" in load_ws
    assert "web_search" not in loaded

    with patch("quip.services.search.web_search", new_callable=AsyncMock) as mock_ws:
        exec_ws = json.loads(await execute_tool_call(None, None, "chat-1", "web_search", json.dumps({"query": "news"})))
    assert "error" in exec_ws
    mock_ws.assert_not_awaited()

    # With search_enabled=True but web_search skill disabled, web_search execution is still blocked.
    set_setting("search_enabled", "true")
    skill_store._skills_cache["web_search"].enabled = False
    with patch("quip.services.search.web_search", new_callable=AsyncMock) as mock_ws:
        exec_ws_disabled = json.loads(
            await execute_tool_call(None, None, "chat-1", "web_search", json.dumps({"query": "news"}))
        )
    assert "error" in exec_ws_disabled
    mock_ws.assert_not_awaited()

    # Disabled sandbox / image_generation / music_generation skills cannot be executed directly.
    skill_store._skills_cache["sandbox"].enabled = False
    skill_store._skills_cache["image_generation"].enabled = False
    skill_store._skills_cache["music_generation"].enabled = False
    fake_manager = SimpleNamespace(available=True, execute=AsyncMock(), write_file=AsyncMock())
    assert "error" in json.loads(
        await execute_tool_call(
            fake_manager, None, "chat-1", "sandbox_execute", json.dumps({"code": "1", "language": "python"})
        )
    )
    assert "error" in json.loads(
        await execute_tool_call(
            fake_manager, None, "chat-1", "sandbox_write_file", json.dumps({"path": "a.txt", "content": "x"})
        )
    )
    fake_manager.execute.assert_not_awaited()
    fake_manager.write_file.assert_not_awaited()

    with patch("quip.services.image_gen.generate_image", new_callable=AsyncMock) as mock_img:
        assert "error" in json.loads(
            await execute_tool_call(None, None, "chat-1", "generate_image", json.dumps({"prompt": "cat"}))
        )
    mock_img.assert_not_awaited()

    with patch("quip.services.music_gen.generate_music", new_callable=AsyncMock) as mock_music:
        assert "error" in json.loads(
            await execute_tool_call(None, None, "chat-1", "generate_music", json.dumps({"prompt": "jazz"}))
        )
    mock_music.assert_not_awaited()

    # Gated role prompt omits disabled image_generation/music_generation.
    gated_prompt = PromptBuilder.build(
        tool_gating_enabled=True,
        locale="en",
        location=None,
        search_enabled=False,
        search_mode=False,
        sandbox_available=False,
    )
    assert "image_generation" not in gated_prompt
    assert "music_generation" not in gated_prompt

    # deep_research_coordinator is internal and cannot be loaded via load_skill.
    from quip.skills.tools.deep_research_coordinator import SKILL as DRC_SKILL

    assert DRC_SKILL["is_internal"] is True
    load_drc = json.loads(
        await execute_tool_call(None, None, "chat-1", "load_skill", json.dumps({"name": "deep_research_coordinator"}))
    )
    assert "error" in load_drc

    # list_skill_index(set()) returns "" (does not leak all skills).
    assert skill_store.list_skill_index(set()) == ""

    # Custom admin category="tool" skill appears in build_enabled_skills().
    enabled_skills = skill_store.build_enabled_skills(search_mode=False, search_enabled=False, sandbox_available=False)
    assert "custom_admin_tool" in enabled_skills


@pytest.mark.asyncio
async def test_build_history_preserves_tool_summary_tool_only_messages_and_skips_role_tool(db_session):
    messages = [
        Message(role="user", content="Generate report"),
        Message(role="tool", content='{"voice_legacy": true}'),
        Message(
            role="assistant",
            content="",
            tool_calls=[
                {
                    "id": "tc-1",
                    "name": "sandbox_execute",
                    "status": "completed",
                    "result": {
                        "stdout": "Report generated successfully.",
                        "exit_code": 0,
                        "files_created": ["report.pdf"],
                    },
                }
            ],
        ),
        Message(
            role="assistant",
            content="Here is your picture.",
            tool_calls=[
                {
                    "id": "tc-2",
                    "name": "generate_image",
                    "status": "completed",
                    "result": {"urls": ["/api/images/cat.png"]},
                }
            ],
        ),
    ]
    history, _ = await _build_history_dicts(messages, {}, is_ollama=False, db=db_session)

    assert all(m["role"] != "tool" for m in history)
    assert len(history) == 3

    tool_only = history[1]
    assert tool_only["role"] == "assistant"
    assert "report.pdf" in tool_only["content"]
    assert len(tool_only["content"]) <= 1500

    img_msg = history[2]
    assert "[Generated image URLs: /api/images/cat.png]" in img_msg["content"]

    huge_summary = format_tool_history_summary(
        [{"name": "sandbox_execute", "status": "completed", "result": {"stdout": "x" * 5000}}]
    )
    assert len(huge_summary) <= 1500

    # StreamResult.persist saves assistant message even when content=="" if tool_executions is non-empty.
    save = AsyncMock()
    sr = StreamResult(
        content="",
        reasoning="",
        tool_executions=[
            {
                "id": "tc-1",
                "name": "sandbox_execute",
                "status": "completed",
                "result": {"files_created": ["report.pdf"]},
            }
        ],
    )
    await sr.persist(save, message_id="m1", chat_id="c1", user_id="u1", model="test/model")
    save.assert_awaited_once()
    assert save.call_args.kwargs["tool_executions"][0]["name"] == "sandbox_execute"


def test_openrouter_cache_control_skips_empty_assistant_tool_msg_and_handles_null_deltas():
    history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "tc-1", "type": "function", "function": {"name": "foo", "arguments": "{}"}}],
        },
        {"role": "tool", "tool_call_id": "tc-1", "content": '{"ok": true}'},
    ]
    original = deepcopy(history)
    body = openrouter.build_request_body("anthropic/claude-sonnet-4.5", history)

    assert history == original
    assert body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    # Empty assistant(content="", tool_calls=[...]) must stay untouched, cache breakpoint walks back to user("hi").
    assert body["messages"][2]["content"] == ""
    assert body["messages"][1]["content"][0]["cache_control"] == {"type": "ephemeral"}


@pytest.mark.asyncio
async def test_openrouter_null_tool_delta_fields_do_not_raise(monkeypatch):
    original_client = httpx.AsyncClient

    def handler(_request):
        sse = (
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":null,"function":null},'
            '{"index":1,"id":"tc-2","function":{"name":null,"arguments":null}}]}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"done"},"finish_reason":"stop"}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, text=sse)

    monkeypatch.setattr(
        openrouter.httpx,
        "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
    )

    chunks = [
        c
        async for c in openrouter.stream_completion(
            messages=[{"role": "user", "content": "hi"}],
            model="test/model",
            api_key="test-key",
        )
    ]
    assert not any(c.error for c in chunks)
    tc_chunks = [c.tool_calls for c in chunks if c.tool_calls]
    assert tc_chunks
    assert tc_chunks[0][0].function_name == ""
    assert tc_chunks[0][0].function_arguments == ""
    assert tc_chunks[0][1].function_name == ""
    assert tc_chunks[0][1].function_arguments == ""


@pytest.mark.asyncio
async def test_ollama_multi_round_tool_calls_unique_ids_dict_args_and_thinking(monkeypatch):
    original_client = httpx.AsyncClient
    posted_bodies: list[dict] = []
    call_idx = 0

    def handler(request: httpx.Request):
        nonlocal call_idx
        call_idx += 1
        posted_bodies.append(json.loads(request.content.decode("utf-8")))
        if call_idx == 1:
            line1 = json.dumps({"message": {"thinking": "Need to search first."}, "done": False})
            line2 = json.dumps(
                {
                    "message": {
                        "tool_calls": [
                            {"function": {"name": "read_url", "arguments": {"url": "https://example.com/1"}}}
                        ]
                    },
                    "done": True,
                    "prompt_eval_count": 10,
                    "eval_count": 5,
                }
            )
            return httpx.Response(200, text=f"{line1}\n{line2}\n")
        if call_idx == 2:
            line1 = json.dumps(
                {
                    "message": {
                        "tool_calls": [
                            {"function": {"name": "read_url", "arguments": {"url": "https://example.com/2"}}}
                        ]
                    },
                    "done": True,
                }
            )
            return httpx.Response(200, text=f"{line1}\n")
        line1 = json.dumps({"message": {"content": "Final answer"}, "done": True})
        return httpx.Response(200, text=f"{line1}\n")

    monkeypatch.setattr(
        ollama.httpx,
        "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
    )

    # Direct provider check for thinking + unique IDs + dict argument normalization without mutating caller input.
    round1_chunks = [
        c
        async for c in ollama.stream_completion(
            messages=[{"role": "user", "content": "hi"}],
            model="qwen3",
            base_url="http://ollama.test",
        )
    ]
    assert any(c.reasoning == "Need to search first." for c in round1_chunks)
    id_round1 = next(c.tool_calls[0].id for c in round1_chunks if c.tool_calls)

    caller_messages = [
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": id_round1,
                    "type": "function",
                    "function": {"name": "read_url", "arguments": '{"url": "https://example.com/1"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": id_round1, "content": '{"content": "ok"}'},
    ]
    caller_snapshot = deepcopy(caller_messages)

    round2_chunks = [
        c
        async for c in ollama.stream_completion(
            messages=caller_messages,
            model="qwen3",
            base_url="http://ollama.test",
        )
    ]
    id_round2 = next(c.tool_calls[0].id for c in round2_chunks if c.tool_calls)
    assert id_round1 != id_round2
    assert isinstance(posted_bodies[1]["messages"][1]["tool_calls"][0]["function"]["arguments"], dict)
    assert posted_bodies[1]["messages"][1]["tool_calls"][0]["function"]["arguments"] == {"url": "https://example.com/1"}
    # Caller messages must remain unmodified (arguments still JSON string).
    assert caller_messages == caller_snapshot


@pytest.mark.asyncio
async def test_final_round_keeps_tools_with_tool_choice_none():
    captured_calls: list[dict] = []

    async def fake_openrouter(**kwargs):
        captured_calls.append(deepcopy(kwargs))
        if len(captured_calls) == 1:
            yield StreamChunk(content="Checking page...")
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id="tc-1",
                        function_name="read_url",
                        function_arguments='{"url": "https://example.com"}',
                    )
                ]
            )
            yield StreamChunk(finish_reason="tool_calls")
        else:
            yield StreamChunk(content="Summary complete.")
            yield StreamChunk(finish_reason="stop")
            yield StreamChunk(usage=UsageInfo(prompt_tokens=10, completion_tokens=5, cost=0.0))

    big_result = json.dumps({"content": "A" * 30_000, "url": "https://example.com"})
    orchestrator = StreamOrchestrator(
        messages=[{"role": "user", "content": "Read and summarize"}],
        model="google/gemini-2.0-flash-001",
        base_url="",
        api_key="test-key",
        tool_gating_enabled=False,
        search_enabled=False,
        search_mode=False,
        sandbox_available=False,
        loaded_skills=set(),
    )

    with (
        patch("quip.services.completion.stream.openrouter.stream_completion", new=fake_openrouter),
        patch(
            "quip.services.completion.stream.ToolExecutor.execute",
            new=AsyncMock(return_value=(None, [("read_url", {"content": "A" * 30_000}, big_result)])),
        ),
    ):
        frames = [frame async for frame in orchestrator.run(chat_id="c1", user_id=uuid4(), max_rounds=2)]

    assert len(captured_calls) == 2
    final_call = captured_calls[1]
    assert final_call["tools"]
    assert final_call["tool_choice"] == "none"

    # Assistant message preserves round_content alongside tool_calls.
    assistant_with_tc = next(m for m in final_call["messages"] if m.get("tool_calls"))
    assert assistant_with_tc["content"] == "Checking page..."

    # Individual tool result appended to self.messages is capped at 24_000 chars.
    tool_msg = next(m for m in final_call["messages"] if m.get("role") == "tool")
    assert len(tool_msg["content"]) <= 24_000
    assert "truncated" in tool_msg["content"]
    assert any(ev == "content" and "Summary complete." in data.get("text", "") for ev, data in _parse_sse(frames))

    # Ollama final_round sends tools=[] and appends a concise final-synthesis directive.
    ollama_calls: list[dict] = []

    async def fake_ollama(**kwargs):
        ollama_calls.append(deepcopy(kwargs))
        if len(ollama_calls) == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id="ollama-tc-abc",
                        function_name="read_url",
                        function_arguments='{"url": "https://example.com"}',
                    )
                ]
            )
            yield StreamChunk(finish_reason="stop")
        else:
            yield StreamChunk(content="Ollama summary.")
            yield StreamChunk(finish_reason="stop")

    ollama_orch = StreamOrchestrator(
        messages=[{"role": "user", "content": "Summarize"}],
        model="ollama/qwen3",
        base_url="http://ollama.test",
        api_key="",
        tool_gating_enabled=False,
        search_enabled=False,
        search_mode=False,
        sandbox_available=False,
        loaded_skills=set(),
    )
    with (
        patch("quip.services.completion.stream.ollama.stream_completion", new=fake_ollama),
        patch(
            "quip.services.completion.stream.ToolExecutor.execute",
            new=AsyncMock(return_value=(None, [("read_url", {"content": "hi"}, '{"content": "hi"}')])),
        ),
    ):
        _ = [frame async for frame in ollama_orch.run(chat_id="c1", user_id=uuid4(), max_rounds=2)]

    assert len(ollama_calls) == 2
    assert ollama_calls[1]["tools"] == []
    assert ollama_calls[1]["messages"][-1]["role"] == "user"
    assert "tool" in ollama_calls[1]["messages"][-1]["content"].lower()


@pytest.mark.asyncio
async def test_get_document_image_injects_multimodal_not_base64_tool_text(db_session, tmp_upload_dir):
    owner = User(email="img-owner@test.dev", username="img-owner", name="Owner", role="user")
    db_session.add(owner)
    await db_session.flush()

    storage_path = f"{owner.id}/chart.png"
    abs_path = tmp_upload_dir / storage_path
    abs_path.parent.mkdir(parents=True)
    png_bytes = _make_png(40, 40)
    abs_path.write_bytes(png_bytes)

    file_rec = File(
        user_id=owner.id,
        filename="report.pdf",
        content_type="application/pdf",
        size=1234,
        file_type="document",
        storage_path=f"{owner.id}/report.pdf",
        embedding_status="completed",
    )
    db_session.add(file_rec)
    await db_session.flush()
    db_session.add(DocumentImage(file_id=file_rec.id, ref="img_2", page=3, storage_path=storage_path, mime="image/png"))
    await db_session.commit()

    raw_tool_out = await execute_tool_call(
        None,
        None,
        "chat-1",
        "get_document_image",
        json.dumps({"ref": "img_2", "file_id": str(file_rec.id)}),
        db=db_session,
        user_id=owner.id,
    )
    parsed_tool_out = json.loads(raw_tool_out)
    assert "image_data_url" not in parsed_tool_out
    assert parsed_tool_out["_attach_image_data_url"].startswith("data:image/png;base64,")
    assert parsed_tool_out["ref"] == "img_2"
    assert parsed_tool_out["page"] == 3

    captured_rounds: list[dict] = []

    async def fake_stream(**kwargs):
        captured_rounds.append(deepcopy(kwargs))
        if len(captured_rounds) == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id="tc-img",
                        function_name="get_document_image",
                        function_arguments=json.dumps({"ref": "img_2", "file_id": str(file_rec.id)}),
                    )
                ]
            )
            yield StreamChunk(finish_reason="tool_calls")
        else:
            yield StreamChunk(content="I see a blue chart.")
            yield StreamChunk(finish_reason="stop")

    orchestrator = StreamOrchestrator(
        messages=[{"role": "user", "content": "Inspect img_2"}],
        model="google/gemini-2.0-flash-001",
        base_url="",
        api_key="test-key",
        tool_gating_enabled=False,
        search_enabled=False,
        search_mode=False,
        sandbox_available=False,
        loaded_skills=set(),
    )

    with (
        patch("quip.services.completion.stream.openrouter.stream_completion", new=fake_stream),
        patch(
            "quip.services.completion.stream.ToolExecutor.execute",
            new=AsyncMock(return_value=(None, [("get_document_image", parsed_tool_out, raw_tool_out)])),
        ),
    ):
        frames = [frame async for frame in orchestrator.run(chat_id="chat-1", user_id=owner.id, max_rounds=3)]

    events = _parse_sse(frames)
    tool_result_ev = next(data for ev, data in events if ev == "tool_result")
    assert len(tool_result_ev["result"]) < 500
    assert "_attach_image_data_url" not in tool_result_ev["result"]
    assert "base64," not in tool_result_ev["result"]

    round2_msgs = captured_rounds[1]["messages"]
    tool_msg = next(m for m in round2_msgs if m["role"] == "tool")
    assert len(tool_msg["content"]) < 500
    assert "_attach_image_data_url" not in tool_msg["content"]
    assert "base64," not in tool_msg["content"]

    multimodal_msg = round2_msgs[-1]
    assert multimodal_msg["role"] == "user"
    assert isinstance(multimodal_msg["content"], list)
    img_part = next(p for p in multimodal_msg["content"] if p["type"] == "image_url")
    assert img_part["image_url"]["url"].startswith("data:image/png;base64,")
    assert base64.b64encode(png_bytes).decode("ascii") in img_part["image_url"]["url"]

    # Also verify Ollama gets images: [b64] instead of image_url content blocks.
    ollama_rounds: list[dict] = []

    async def fake_ollama(**kwargs):
        ollama_rounds.append(deepcopy(kwargs))
        if len(ollama_rounds) == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id="ollama-img-1",
                        function_name="get_document_image",
                        function_arguments=json.dumps({"ref": "img_2", "file_id": str(file_rec.id)}),
                    )
                ]
            )
            yield StreamChunk(finish_reason="stop")
        else:
            yield StreamChunk(content="Blue chart via Ollama.")
            yield StreamChunk(finish_reason="stop")

    ollama_orch = StreamOrchestrator(
        messages=[{"role": "user", "content": "Inspect img_2"}],
        model="ollama/llava",
        base_url="http://ollama.test",
        api_key="",
        tool_gating_enabled=False,
        search_enabled=False,
        search_mode=False,
        sandbox_available=False,
        loaded_skills=set(),
    )
    with (
        patch("quip.services.completion.stream.ollama.stream_completion", new=fake_ollama),
        patch(
            "quip.services.completion.stream.ToolExecutor.execute",
            new=AsyncMock(return_value=(None, [("get_document_image", parsed_tool_out, raw_tool_out)])),
        ),
    ):
        _ = [frame async for frame in ollama_orch.run(chat_id="chat-1", user_id=owner.id, max_rounds=3)]

    ollama_mm_msg = ollama_rounds[1]["messages"][-1]
    assert ollama_mm_msg["role"] == "user"
    assert isinstance(ollama_mm_msg["content"], str)
    assert ollama_mm_msg["images"] == [base64.b64encode(png_bytes).decode("ascii")]


@pytest.mark.asyncio
async def test_admin_settings_defaults_tool_gating_false(client, auth_headers):
    from quip.routers.admin import SettingsResponse

    assert SettingsResponse(openrouter_api_key_set=False).tool_gating_enabled is False

    res = await client.get("/api/admin/settings", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["tool_gating_enabled"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("search_mode", "expected_error"),
    [
        (False, "Tool round limit reached before the model produced a final response."),
        (True, "Search answer requested another tool after synthesis began."),
    ],
    ids=["chat-mode", "search-mode"],
)
async def test_final_round_tool_call_emits_mode_accurate_error(search_mode, expected_error):
    async def fake_openrouter(**_kwargs):
        yield StreamChunk(
            tool_calls=[
                ToolCallDelta(
                    index=0,
                    id="tc-final",
                    function_name="read_url",
                    function_arguments='{"url": "https://example.com"}',
                )
            ]
        )
        yield StreamChunk(finish_reason="tool_calls")

    orchestrator = StreamOrchestrator(
        messages=[{"role": "user", "content": "Loop"}],
        model="google/gemini-2.0-flash-001",
        base_url="",
        api_key="test-key",
        tool_gating_enabled=False,
        search_enabled=search_mode,
        search_mode=search_mode,
        sandbox_available=False,
        loaded_skills=set(),
    )

    with patch("quip.services.completion.stream.openrouter.stream_completion", new=fake_openrouter):
        frames = [frame async for frame in orchestrator.run(chat_id="c1", user_id=uuid4(), max_rounds=1)]

    events = _parse_sse(frames)
    assert events == [("finish", {"reason": "tool_calls"}), ("error", {"error": expected_error})]
