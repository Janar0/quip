import asyncio
import json
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from quip.core.config import set_setting
from quip.main import app
from quip.models.chat import Chat, ChatRun, Message
from quip.models.user import User
from quip.providers.types import StreamChunk, ToolCallDelta, UsageInfo
from quip.services.chat_run_snapshot import _snapshot_json_bytes, bounded_snapshot
from quip.services.chat_run_types import MAX_SNAPSHOT_BYTES, ChatRunSpec
from quip.services.chat_runs import ChatRunManager
from quip.services.research import _stream_loop, orchestrator, sub_agents
from quip.services.research.limits import ResearchLimits
from quip.services.research.run_manager import ResearchRunManager, ResearchRunSpec
from quip.services.research.tools import ORCHESTRATOR_TOOLS
from quip.services.research.types import ResearchEvent, ResearchSession, SubAgentHandle


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        event = ""
        data = ""
        for line in block.split("\n"):
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if event and data:
            events.append((event, json.loads(data)))
    return events


async def _noop_emit(_event):
    return None


@pytest.mark.asyncio
async def test_subagents_stream_truly_in_parallel(monkeypatch):
    session = ResearchSession(
        query="parallel test",
        emit=_noop_emit,
        model="mock-model",
        is_ollama=False,
        api_key="k",
        ollama_url="",
        max_cost_usd=1.0,
    )
    entered = 0
    all_entered = asyncio.Event()

    def fake_stream_completion(**_kwargs):
        async def stream():
            nonlocal entered
            entered += 1
            if entered == 3:
                all_entered.set()
            await asyncio.wait_for(all_entered.wait(), timeout=2.0)
            yield StreamChunk(content="ok", usage=UsageInfo(cost=0.02), finish_reason="stop")

        return stream()

    monkeypatch.setattr(_stream_loop.openrouter, "stream_completion", fake_stream_completion)

    results = await asyncio.gather(
        *(
            _stream_loop._run_sub_stream_loop(
                session,
                f"search-{i}",
                "sys",
                f"goal-{i}",
                [],
                1,
                "subagent_progress",
            )
            for i in range(3)
        )
    )

    assert entered == 3
    assert [text for text, _usage in results] == ["ok", "ok", "ok"]
    assert session.reserved_cost == 0.0
    assert session.total_usage.cost == pytest.approx(0.06)


@pytest.mark.asyncio
async def test_sandbox_subagent_uses_real_user_uuid_and_chat_id(monkeypatch):
    real_user_id = uuid4()
    real_chat_id = str(uuid4())
    session = ResearchSession(
        query="run code",
        emit=_noop_emit,
        model="mock-model",
        is_ollama=False,
        api_key="k",
        ollama_url="",
        user_id=real_user_id,
        chat_id=real_chat_id,
    )

    calls = 0

    def fake_stream_completion(**_kwargs):
        nonlocal calls
        calls += 1

        async def stream():
            if calls == 1:
                yield StreamChunk(
                    tool_calls=[
                        ToolCallDelta(
                            index=0,
                            id="tc-sb-1",
                            function_name="sandbox_execute",
                            function_arguments='{"code":"print(1)"}',
                        )
                    ],
                    finish_reason="tool_calls",
                )
            else:
                yield StreamChunk(content='{"summary":"done"}', finish_reason="stop")

        return stream()

    seen: dict = {}

    class FakeSandboxManager:
        available = True

        async def get_or_create(self, user_id, _db):
            seen["get_or_create_user_id"] = user_id
            return object()

        async def ensure_chat_dir(self, _sandbox, chat_id):
            seen["ensure_chat_dir_chat_id"] = chat_id

    async def fake_execute_tool_call(_mgr, _sb, chat_id, tool_name, _args, **_kwargs):
        seen["exec_chat_id"] = chat_id
        seen["exec_tool_name"] = tool_name
        seen["exec_user_id"] = _kwargs.get("user_id")
        return json.dumps({"stdout": "1\n", "exit_code": 0})

    class DummyDbCtx:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *_args):
            return None

    monkeypatch.setattr(_stream_loop.openrouter, "stream_completion", fake_stream_completion)
    monkeypatch.setattr(_stream_loop, "sandbox_manager", FakeSandboxManager())
    monkeypatch.setattr(_stream_loop, "execute_tool_call", fake_execute_tool_call)
    monkeypatch.setattr("quip.database.async_session", lambda: DummyDbCtx())

    content, _usage = await _stream_loop._run_sub_stream_loop(
        session,
        "sandbox-abc12345",
        "sys",
        "run print(1)",
        [],
        3,
        "subagent_progress",
    )

    assert content == '{"summary":"done"}'
    assert seen["get_or_create_user_id"] == real_user_id
    assert seen["ensure_chat_dir_chat_id"] == real_chat_id
    assert seen["exec_chat_id"] == real_chat_id
    assert seen["exec_user_id"] == real_user_id
    assert seen["exec_tool_name"] == "sandbox_execute"

    # Also verify None user_id fails explicitly instead of falling back to 0.
    calls = 0
    seen.clear()
    no_user_session = ResearchSession(
        query="run code",
        emit=_noop_emit,
        model="mock-model",
        is_ollama=False,
        api_key="k",
        ollama_url="",
        user_id=None,
        chat_id=real_chat_id,
    )
    await _stream_loop._run_sub_stream_loop(
        no_user_session,
        "sandbox-nousr",
        "sys",
        "run print(1)",
        [],
        3,
        "subagent_progress",
    )
    assert "get_or_create_user_id" not in seen
    assert "exec_user_id" not in seen


@pytest.mark.asyncio
async def test_orchestrator_passes_chat_history_rag_and_uses_tool_choice_none_on_final_synthesis(monkeypatch):
    async def run_case(*, is_ollama: bool):
        captured_calls = []
        events = []

        async def emit(event):
            events.append(event)

        async def fake_stream(_session, messages, tools, tool_choice=None):
            captured_calls.append(
                {
                    "messages": [dict(m) for m in messages],
                    "tools": tools,
                    "tool_choice": tool_choice,
                }
            )

            async def stream():
                if len(captured_calls) == 1:
                    yield StreamChunk(
                        tool_calls=[
                            ToolCallDelta(
                                index=0,
                                id="call-spawn",
                                function_name="spawn_search_agent",
                                function_arguments='{"goal":"angle"}',
                            )
                        ],
                        finish_reason="tool_calls",
                    )
                elif len(captured_calls) == 2:
                    yield StreamChunk(
                        tool_calls=[
                            ToolCallDelta(
                                index=0,
                                id="call-wait",
                                function_name="wait_for_any_result",
                                function_arguments="{}",
                            )
                        ],
                        finish_reason="tool_calls",
                    )
                else:
                    yield StreamChunk(content="Final report [1].", finish_reason="stop")

            return stream()

        async def fake_execute(session, name, _args):
            if name == "spawn_search_agent":
                done_task = asyncio.create_task(asyncio.sleep(0))
                await done_task
                session.handles["search-1"] = SubAgentHandle(
                    task_id="search-1",
                    kind="search",
                    task=done_task,
                    status="done",
                    result={"summary": "ok"},
                )
                return json.dumps({"task_id": "search-1", "status": "running"})
            return json.dumps({"task_id": "search-1", "status": "done", "result": {"summary": "ok"}})

        steering_once = False

        async def steering_reader():
            nonlocal steering_once
            if not steering_once:
                steering_once = True
                return [{"id": "steer-1", "instruction": "Focus on benchmarks"}]
            return []

        monkeypatch.setattr(orchestrator, "_stream", fake_stream)
        monkeypatch.setattr(orchestrator, "execute_research_tool", fake_execute)
        monkeypatch.setattr(orchestrator, "get_skill", lambda _name: None)

        await orchestrator.run_deep_research(
            "Current Q",
            emit,
            model="ollama/llama3" if is_ollama else "anthropic/claude-sonnet-4",
            is_ollama=is_ollama,
            limits=ResearchLimits(max_orchestrator_rounds=2),
            steering_reader=steering_reader,
            history=[
                {"role": "user", "content": "Prior Q"},
                {"role": "assistant", "content": "Prior A"},
                {"role": "user", "content": "Current Q"},
            ],
            rag_context="Doc snippet",
        )
        return captured_calls, events

    or_calls, or_events = await run_case(is_ollama=False)
    first_msgs = or_calls[0]["messages"]
    assert "Doc snippet" in first_msgs[0]["content"]
    assert [m["content"] for m in first_msgs[1:4]] == ["Prior Q", "Prior A", "Current Q"]
    # Verify steering_applied includes truncated instruction.
    steer_events = [e.data for e in or_events if e.type == "steering_applied"]
    assert steer_events and steer_events[0]["id"] == "steer-1"
    assert steer_events[0]["instruction"] == "Focus on benchmarks"
    # Final synthesis round on OpenRouter keeps ORCHESTRATOR_TOOLS with tool_choice="none".
    assert len(or_calls) == 3
    assert or_calls[2]["tools"] == ORCHESTRATOR_TOOLS
    assert or_calls[2]["tool_choice"] == "none"

    ollama_calls, _ = await run_case(is_ollama=True)
    assert len(ollama_calls) == 3
    assert ollama_calls[2]["tools"] == []
    assert ollama_calls[2]["tool_choice"] is None


@pytest.mark.asyncio
async def test_research_collects_unified_citation_ids_and_images_and_strips_trailing_sources(db_session, monkeypatch):
    owner = User(email=f"{uuid4()}@test.dev", username=f"u-{uuid4().hex[:12]}", name="Research User")
    db_session.add(owner)
    await db_session.flush()
    chat = Chat(user_id=owner.id, title="Citation test")
    db_session.add(chat)
    await db_session.flush()
    msg = Message(chat_id=chat.id, role="assistant", content="", model="mock-model")
    db_session.add(msg)
    await db_session.flush()
    run = ChatRun(
        chat_id=chat.id,
        user_id=owner.id,
        assistant_message_id=msg.id,
        status="queued",
        model="mock-model",
        run_metadata={
            "schema_version": 1,
            "task_kind": "research",
            "revision": 1,
            "context_version": 1,
            "cancel_requested": False,
            "steering": [],
            "snapshot": {},
        },
    )
    db_session.add(run)
    await db_session.flush()
    owner_id, chat_id, msg_id, run_id = owner.id, chat.id, msg.id, run.id
    await db_session.commit()

    # 1) Verify search sub-agent collects registered_sources + search_images event.
    emitted: list[ResearchEvent] = []

    async def capture_emit(event):
        emitted.append(event)

    session = ResearchSession(
        query="topic",
        emit=capture_emit,
        model="mock-model",
        is_ollama=False,
        api_key="k",
        ollama_url="",
        user_id=owner_id,
        chat_id=str(chat_id),
    )
    session.handles["search-1"] = SubAgentHandle(
        task_id="search-1",
        kind="search",
        task=asyncio.create_task(asyncio.sleep(0)),
    )
    step = 0

    def fake_search_stream(**_kwargs):
        nonlocal step
        step += 1

        async def stream():
            if step == 1:
                yield StreamChunk(
                    tool_calls=[
                        ToolCallDelta(
                            index=0,
                            id="ws-1",
                            function_name="web_search",
                            function_arguments='{"query":"topic"}',
                        )
                    ],
                    finish_reason="tool_calls",
                )
            else:
                yield StreamChunk(content='{"summary":"Found facts [1] [2]."}', finish_reason="stop")

        return stream()

    search_payload = {
        "status": "success",
        "results": [
            {"title": "Alpha", "url": "https://alpha.example.org/a", "snippet": "A"},
            {"title": "Beta", "url": "https://beta.example.org/b", "snippet": "B"},
        ],
        "images": [
            {
                "img_src": "https://img.example.org/1.jpg",
                "thumbnail_src": "https://img.example.org/1t.jpg",
                "title": "1",
            },
            {
                "img_src": "https://img.example.org/2.jpg",
                "thumbnail_src": "https://img.example.org/2t.jpg",
                "title": "2",
            },
        ],
    }

    async def fake_execute_tool(_mgr, _sb, _cid, _name, _args, **_kwargs):
        return json.dumps(search_payload)

    monkeypatch.setattr(_stream_loop.openrouter, "stream_completion", fake_search_stream)
    monkeypatch.setattr(_stream_loop, "execute_tool_call", fake_execute_tool)
    monkeypatch.setattr(sub_agents, "get_skill", lambda _name: None)

    await sub_agents._run_search_sub_agent(session, "search-1", "topic", max_queries=5)

    sub_result = session.handles["search-1"].result
    assert sub_result is not None
    assert [s["citation_id"] for s in sub_result["registered_sources"]] == [1, 2]
    assert [s["url"] for s in sub_result["registered_sources"]] == [
        "https://alpha.example.org/a",
        "https://beta.example.org/b",
    ]
    sources_events = [e.data["sources"] for e in emitted if e.type == "sources"]
    assert sources_events and [s["num"] for s in sources_events[-1]] == [1, 2]
    img_events = [e.data["images"] for e in emitted if e.type == "search_images"]
    assert img_events and len(img_events[0]) == 2

    # 2) Verify ResearchRunManager strips coordinator's trailing Sources block, emits
    # content_replace, and ChatRunManager persists sources + search_images to Message.meta.
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    async def fake_runner(context, *, emit, **_kwargs):
        await emit(ResearchEvent("subagent_spawned", {"task_id": "search-1", "kind": "search", "goal": "topic"}))
        await emit(ResearchEvent("subagent_progress", {"task_id": "search-1", "detail": "Searching " * 25}))
        await emit(
            ResearchEvent(
                "subagent_result",
                {"task_id": "search-1", "kind": "search", "result": {"summary": "Collected 2 sources"}},
            )
        )
        await emit(ResearchEvent("sources", {"sources": sources_events[-1]}))
        await emit(ResearchEvent("search_images", {"images": img_events[0], "append": True}))
        await emit(
            ResearchEvent(
                "content",
                {
                    "text": (
                        "Comprehensive answer [1] [2].\n\n---\n**Sources:**\n[1] Fake - https://evil.example.org/fake"
                    )
                },
            )
        )
        await emit(ResearchEvent("done", {}))

    task_manager = ChatRunManager(factory, runner_mode="single_process")
    research_manager = ResearchRunManager(task_manager, runner=fake_runner)
    subscription = await research_manager.start(
        ResearchRunSpec(
            run=ChatRunSpec(
                run_id=run_id,
                chat_id=chat_id,
                user_id=owner_id,
                assistant_message_id=msg_id,
                task_kind="research",
            ),
            query="topic",
            model="mock-model",
        )
    )
    try:
        streamed_events = [ev async for ev in subscription]
    finally:
        await subscription.aclose()
        await task_manager.close()

    replace_events = [ev["data"]["text"] for ev in streamed_events if ev["type"] == "content_replace"]
    assert replace_events == ["Comprehensive answer [1] [2]."]

    snapshots = [ev["data"]["snapshot"] for ev in streamed_events if ev["type"] == "research_snapshot"]
    assert snapshots
    last_sub = snapshots[-1]["subagents"]["search-1"]
    assert last_sub["status"] == "done"
    assert last_sub["result"] == "Collected 2 sources"
    assert last_sub["detail"].endswith("Searching ")

    db_session.expire_all()
    saved_msg = (await db_session.execute(select(Message).where(Message.id == msg_id))).scalar_one()
    assert saved_msg.content == "Comprehensive answer [1] [2]."
    assert saved_msg.meta is not None
    assert [s["num"] for s in saved_msg.meta["sources"]] == [1, 2]
    assert len(saved_msg.meta["search_images"]) == 2


@pytest.mark.asyncio
async def test_research_mode_honors_research_model_setting_and_generates_title_for_new_chat(client, auth_headers):
    set_setting("openrouter_api_key", "mock-key")
    set_setting("research_enabled", "true")
    set_setting("research_runner_mode", "single_process")
    set_setting("research_model", "anthropic/claude-sonnet-4")
    set_setting("rag_enabled", "false")
    set_setting("sandbox_enabled", "false")
    set_setting("tool_gating_enabled", "false")
    set_setting("model_whitelist", "")

    captured_specs: list[ResearchRunSpec] = []

    class FakeSubscription:
        def __init__(self):
            self._items = [
                {"type": "content", "data": {"text": "Researched."}},
                {"type": "run_status", "data": {"status": "completed", "error": None}},
            ]
            self._idx = 0

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._idx >= len(self._items):
                raise StopAsyncIteration
            item = self._items[self._idx]
            self._idx += 1
            return item

        async def aclose(self):
            return None

    class FakeResearchManager:
        async def start(self, spec: ResearchRunSpec):
            captured_specs.append(spec)
            return FakeSubscription()

    old_research = getattr(app.state, "research_run_manager", None)
    app.state.research_run_manager = FakeResearchManager()
    try:
        with (
            patch("quip.services.completion.service._copy_attachments_to_sandbox", new_callable=AsyncMock),
            patch(
                "quip.services.completion.service.PromptBuilder.inject_rag",
                new_callable=AsyncMock,
                side_effect=lambda sys_prompt, *_a, **_kw: sys_prompt + "\n\nRAG_CONTEXT_CHUNK",
            ),
            patch(
                "quip.services.completion.service.generate_chat_identity",
                new_callable=AsyncMock,
                return_value=("Quantum Research", "🔬"),
            ),
            patch(
                "quip.services.completion.service._generate_identity",
                side_effect=lambda _chat, _q, _m: _yield_title("Quantum Research", "🔬"),
            ),
        ):
            response = await client.post(
                "/api/chat/completions",
                headers=auth_headers,
                json={
                    "model": "google/gemini-2.0-flash-001",
                    "message": "Research quantum computing",
                    "mode_hint": "research",
                },
            )
    finally:
        if old_research is None:
            del app.state.research_run_manager
        else:
            app.state.research_run_manager = old_research

    assert response.status_code == 200
    assert len(captured_specs) == 1
    spec = captured_specs[0]
    assert spec.model == "anthropic/claude-sonnet-4"
    assert spec.research_model_resolved is True
    assert spec.generate_title_query == "Research quantum computing"
    assert spec.history and spec.history[-1]["role"] == "user"
    assert "RAG_CONTEXT_CHUNK" in spec.rag_context

    events = _parse_sse(response.text)
    title_events = [data for name, data in events if name == "title"]
    assert title_events == [{"title": "Quantum Research", "emoji": "🔬"}]


async def _yield_title(title: str, emoji: str):
    from quip.services.streaming import sse_event

    yield sse_event("title", {"title": title, "emoji": emoji})


def test_snapshot_preserves_subagent_detail_result_error_and_50_numbered_sources():
    raw_sources = [
        {
            "num": idx,
            "title": f"Source {idx}",
            "url": f"https://s{idx}.example.org/page",
            "domain": f"s{idx}.example.org",
        }
        for idx in range(1, 56)
    ]
    raw_snapshot = {
        "subagents": {
            "search-1": {
                "task_id": "search-1",
                "kind": "search",
                "status": "done",
                "goal": "Find facts",
                "detail": "d" * 800,
                "result": "r" * 800,
            },
            "sandbox-1": {
                "task_id": "sandbox-1",
                "kind": "sandbox",
                "status": "error",
                "goal": "Compute",
                "error": "e" * 700,
            },
        },
        "sources": raw_sources,
    }

    snap = bounded_snapshot(raw_snapshot)
    assert _snapshot_json_bytes(snap) <= MAX_SNAPSHOT_BYTES
    assert snap["truncated"] is True
    assert len(snap["sources"]) == 50
    assert snap["sources"][0]["num"] == 1
    assert snap["sources"][0]["domain"] == "s1.example.org"
    assert snap["sources"][49]["num"] == 50
    assert snap["sources"][49]["domain"] == "s50.example.org"

    s1 = snap["subagents"]["search-1"]
    assert len(s1["detail"].encode("utf-8")) == 600
    assert len(s1["result"].encode("utf-8")) == 600
    sb1 = snap["subagents"]["sandbox-1"]
    assert len(sb1["error"].encode("utf-8")) == 500


@pytest.mark.asyncio
async def test_orchestrator_deduplicates_user_turn_with_attached_document_summary(monkeypatch):
    query = "Summarize attached report"
    history_content = f"{query}\n[Attached document: report.pdf]\nRevenue rose 12%."
    captured_messages: list[dict] = []

    async def fake_stream(_session, messages, _tools, tool_choice=None):
        captured_messages.extend(dict(m) for m in messages)

        async def stream():
            yield StreamChunk(content="Summary complete.", finish_reason="stop")

        return stream()

    monkeypatch.setattr(orchestrator, "_stream", fake_stream)
    monkeypatch.setattr(orchestrator, "get_skill", lambda _name: None)

    await orchestrator.run_deep_research(
        query,
        _noop_emit,
        model="anthropic/claude-sonnet-4",
        history=[{"role": "user", "content": history_content}],
    )

    user_messages = [m for m in captured_messages if m.get("role") == "user"]
    assert len(user_messages) == 1
    assert user_messages[0]["content"] == history_content


@pytest.mark.asyncio
async def test_concurrent_emit_calls_serialize_snapshots_without_regression(db_session):
    from quip.services.chat_runs import RunExecutionContext

    owner = User(email=f"{uuid4()}@test.dev", username=f"u-{uuid4().hex[:12]}", name="Race User")
    db_session.add(owner)
    await db_session.flush()
    chat = Chat(user_id=owner.id, title="Snapshot race test")
    db_session.add(chat)
    await db_session.flush()
    msg = Message(chat_id=chat.id, role="assistant", content="", model="mock-model")
    db_session.add(msg)
    await db_session.flush()
    run = ChatRun(
        chat_id=chat.id,
        user_id=owner.id,
        assistant_message_id=msg.id,
        status="queued",
        model="mock-model",
        run_metadata={
            "schema_version": 1,
            "task_kind": "research",
            "revision": 1,
            "context_version": 1,
            "cancel_requested": False,
            "steering": [],
            "snapshot": {},
        },
    )
    db_session.add(run)
    await db_session.flush()
    owner_id, chat_id, msg_id, run_id = owner.id, chat.id, msg.id, run.id
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    orig_update_snapshot = RunExecutionContext.update_snapshot
    first_write_started = asyncio.Event()
    second_emit_done = asyncio.Event()
    active_writes = 0
    max_active_writes = 0
    written_sources: list[list[dict]] = []

    async def delayed_update_snapshot(self, **patch):
        nonlocal active_writes, max_active_writes
        active_writes += 1
        max_active_writes = max(max_active_writes, active_writes)
        try:
            sources = patch.get("sources")
            if isinstance(sources, list) and sources:
                written_sources.append([dict(s) for s in sources])
                if len(sources) == 1 and not first_write_started.is_set():
                    first_write_started.set()
                    try:
                        await asyncio.wait_for(second_emit_done.wait(), timeout=0.05)
                    except TimeoutError:
                        pass
            return await orig_update_snapshot(self, **patch)
        finally:
            active_writes -= 1

    ev1 = ResearchEvent(
        "sources",
        {"sources": [{"num": 1, "url": "https://one.example.org/1", "title": "Initial"}]},
    )
    ev2 = ResearchEvent(
        "sources",
        {
            "sources": [
                {"num": 1, "url": "https://one.example.org/1", "title": "Updated"},
                {"num": 2, "url": "https://two.example.org/2", "title": "Second"},
            ]
        },
    )

    async def fake_runner(_context, *, emit, **_kwargs):
        task1 = asyncio.create_task(emit(ev1))
        await asyncio.wait_for(first_write_started.wait(), timeout=2.0)

        async def emit_second():
            await emit(ev2)
            second_emit_done.set()

        task2 = asyncio.create_task(emit_second())
        await asyncio.gather(task1, task2)
        await emit(ResearchEvent("done", {}))

    task_manager = ChatRunManager(factory, runner_mode="single_process")
    research_manager = ResearchRunManager(task_manager, runner=fake_runner)
    with patch.object(RunExecutionContext, "update_snapshot", delayed_update_snapshot):
        subscription = await research_manager.start(
            ResearchRunSpec(
                run=ChatRunSpec(
                    run_id=run_id,
                    chat_id=chat_id,
                    user_id=owner_id,
                    assistant_message_id=msg_id,
                    task_kind="research",
                ),
                query="race test",
                model="mock-model",
            )
        )
        try:
            streamed_events = [ev async for ev in subscription]
        finally:
            await subscription.aclose()
            await task_manager.close()

    expected_sources = [
        {"num": 1, "url": "https://one.example.org/1", "title": "Updated"},
        {"num": 2, "url": "https://two.example.org/2", "title": "Second"},
    ]
    assert max_active_writes == 1
    assert len(written_sources) == 2
    assert written_sources[0] == [{"num": 1, "url": "https://one.example.org/1", "title": "Initial"}]
    assert written_sources[1] == expected_sources

    source_events = [ev["data"]["sources"] for ev in streamed_events if ev["type"] == "sources"]
    assert source_events[-1] == expected_sources
    snapshots = [ev["data"]["snapshot"] for ev in streamed_events if ev["type"] == "research_snapshot"]
    assert snapshots[-1]["sources"] == expected_sources

    db_session.expire_all()
    saved_run = (await db_session.execute(select(ChatRun).where(ChatRun.id == run_id))).scalar_one()
    assert saved_run.run_metadata["snapshot"]["sources"] == expected_sources
