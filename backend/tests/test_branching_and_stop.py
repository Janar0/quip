"""Tests for chat pagination, explicit parent_id branching, stop persistence, and leased chat runs."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from quip.core.config import set_setting
from quip.models.chat import Chat, ChatRun, Message
from quip.models.user import User
from quip.providers.openrouter import StreamChunk
from quip.services.chat_runs import interrupt_active_runs
from quip.services.completion.results import StreamResult
from quip.services.streaming import sse_event

MODEL = "google/gemini-2.0-flash-001"


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        ev = ""
        data = ""
        for line in block.split("\n"):
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if ev and data:
            events.append((ev, json.loads(data)))
    return events


async def _make_user_and_chat(db_session, *, title="Pagination Test"):
    user = User(email=f"{uuid4()}@test.dev", username=f"u-{uuid4().hex[:12]}", name="Tester")
    db_session.add(user)
    await db_session.flush()
    chat = Chat(user_id=user.id, title=title)
    db_session.add(chat)
    await db_session.flush()
    return user, chat


@pytest.mark.asyncio
async def test_get_chat_sets_has_more_messages_when_exceeding_limit(client, auth_headers, db_session):
    created = await client.post("/api/chats", headers=auth_headers, json={"title": "Long Chat"})
    assert created.status_code == 201
    chat_id = UUID(created.json()["id"])

    base = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    prev_id = None
    for idx in range(5):
        msg = Message(
            chat_id=chat_id,
            parent_id=prev_id,
            role="user" if idx % 2 == 0 else "assistant",
            content=f"Message {idx}",
            created_at=base + timedelta(seconds=idx),
        )
        db_session.add(msg)
        await db_session.flush()
        prev_id = msg.id
    await db_session.commit()

    page = await client.get(f"/api/chats/{chat_id}?limit=3", headers=auth_headers)
    assert page.status_code == 200
    body = page.json()
    assert len(body["messages"]) == 3
    assert [m["content"] for m in body["messages"]] == ["Message 2", "Message 3", "Message 4"]
    assert body["has_more_messages"] is True

    full = await client.get(f"/api/chats/{chat_id}?limit=5", headers=auth_headers)
    assert full.status_code == 200
    full_body = full.json()
    assert len(full_body["messages"]) == 5
    assert full_body["has_more_messages"] is False


@pytest.mark.asyncio
async def test_reply_on_older_branch_uses_explicit_parent_id_and_branch_history(client, auth_headers, db_session):
    set_setting("openrouter_api_key", "test-key")
    set_setting("rag_enabled", "false")
    set_setting("artifacts_enabled", "false")
    set_setting("sandbox_enabled", "false")

    chat_res = await client.post("/api/chats", headers=auth_headers, json={"title": "Branched Chat"})
    other_chat_res = await client.post("/api/chats", headers=auth_headers, json={"title": "Other Chat"})
    chat_id = UUID(chat_res.json()["id"])
    other_chat_id = UUID(other_chat_res.json()["id"])

    base = datetime(2027, 1, 1, 12, 0, 0, tzinfo=UTC)
    root = Message(chat_id=chat_id, role="user", content="Root prompt", created_at=base)
    db_session.add(root)
    await db_session.flush()

    branch_a_user = Message(
        chat_id=chat_id,
        parent_id=root.id,
        role="user",
        content="Branch A question",
        created_at=base + timedelta(seconds=1),
    )
    db_session.add(branch_a_user)
    await db_session.flush()
    branch_a_leaf = Message(
        chat_id=chat_id,
        parent_id=branch_a_user.id,
        role="assistant",
        content="Branch A answer",
        created_at=base + timedelta(seconds=2),
    )
    db_session.add(branch_a_leaf)

    branch_b_user = Message(
        chat_id=chat_id,
        parent_id=root.id,
        role="user",
        content="Branch B question",
        created_at=base + timedelta(seconds=3),
    )
    db_session.add(branch_b_user)
    await db_session.flush()
    branch_b_leaf = Message(
        chat_id=chat_id,
        parent_id=branch_b_user.id,
        role="assistant",
        content="Branch B answer",
        created_at=base + timedelta(seconds=4),
    )
    db_session.add(branch_b_leaf)

    other_msg = Message(chat_id=other_chat_id, role="user", content="Foreign message", created_at=base)
    db_session.add(other_msg)
    await db_session.commit()

    captured_messages = []

    async def capturing_stream(**kwargs):
        captured_messages.extend(kwargs.get("messages", []))
        yield StreamChunk(content="Follow-up on A")
        yield StreamChunk(finish_reason="stop")

    with (
        patch("quip.services.completion.stream.openrouter.stream_completion", new=capturing_stream),
        patch("quip.services.completion.service.save_assistant_message", new_callable=AsyncMock),
    ):
        res = await client.post(
            "/api/chat/completions",
            headers=auth_headers,
            json={
                "chat_id": str(chat_id),
                "model": MODEL,
                "message": "Continue branch A",
                "parent_id": str(branch_a_leaf.id),
            },
        )

    assert res.status_code == 200
    events = _parse_sse(res.text)
    chat_ev = next(data for ev, data in events if ev == "chat")
    assert chat_ev["user_parent_id"] == str(branch_a_leaf.id)

    new_user = await db_session.get(Message, UUID(chat_ev["user_message_id"]))
    assert new_user is not None
    assert new_user.parent_id == branch_a_leaf.id

    run = await db_session.get(ChatRun, UUID(chat_ev["run_id"]))
    assert run is not None
    assert run.run_metadata["schema_version"] == 1
    assert run.run_metadata["task_kind"] == "chat"
    assert run.run_metadata["runner_owner_id"]
    assert run.run_metadata["runner_heartbeat_at"]

    history_contents = [str(m.get("content", "")) for m in captured_messages if m.get("role") != "system"]
    assert "Branch A question" in history_contents
    assert "Branch A answer" in history_contents
    assert "Continue branch A" in history_contents
    assert "Branch B question" not in history_contents
    assert "Branch B answer" not in history_contents

    invalid = await client.post(
        "/api/chat/completions",
        headers=auth_headers,
        json={
            "chat_id": str(chat_id),
            "model": MODEL,
            "message": "Cross-chat parent",
            "parent_id": str(other_msg.id),
        },
    )
    assert invalid.status_code in {400, 404}


@pytest.mark.asyncio
async def test_stop_cancelled_stream_persists_partial_content():
    entered_wait = asyncio.Event()
    save = AsyncMock()

    async def slow_frames():
        yield sse_event("content", {"text": "partial text"})
        entered_wait.set()
        await asyncio.Event().wait()

    prompt = SimpleNamespace(search_mode=False, locale="en", model=MODEL, api_key="test-key")
    result = StreamResult()
    received = []

    async def consume():
        async for frame in result.stream(
            slow_frames(),
            prompt=prompt,
            save=save,
            message_id=str(uuid4()),
            chat_id=str(uuid4()),
            user_id=uuid4(),
        ):
            received.append(frame)

    task = asyncio.create_task(consume())
    await asyncio.wait_for(entered_wait.wait(), timeout=1.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert received
    save.assert_awaited_once()
    assert save.call_args.args[3] == "partial text"


@pytest.mark.asyncio
async def test_stale_leased_chat_run_interrupted_while_fresh_chat_run_preserved(db_session):
    user, chat = await _make_user_and_chat(db_session, title="Lease Recovery")
    now = datetime.now(UTC)

    async def add_chat_run(metadata: dict):
        msg = Message(chat_id=chat.id, role="assistant", content="", model=MODEL)
        db_session.add(msg)
        await db_session.flush()
        run = ChatRun(
            chat_id=chat.id,
            user_id=user.id,
            assistant_message_id=msg.id,
            status="running",
            model=MODEL,
            run_metadata=metadata,
        )
        db_session.add(run)
        await db_session.flush()
        return run.id

    fresh_id = await add_chat_run(
        {
            "schema_version": 1,
            "task_kind": "chat",
            "runner_owner_id": "live-owner",
            "runner_heartbeat_at": now.isoformat(),
        }
    )
    stale_id = await add_chat_run(
        {
            "schema_version": 1,
            "task_kind": "chat",
            "runner_owner_id": "crashed-owner",
            "runner_heartbeat_at": (now - timedelta(minutes=2)).isoformat(),
        }
    )
    ownerless_id = await add_chat_run(
        {
            "schema_version": 1,
            "task_kind": "chat",
        }
    )
    await db_session.commit()

    session_factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    await interrupt_active_runs(session_factory)

    db_session.expire_all()
    rows = {
        row.id: row
        for row in (await db_session.execute(select(ChatRun).where(ChatRun.id.in_([fresh_id, stale_id, ownerless_id]))))
        .scalars()
        .all()
    }
    assert rows[stale_id].status == "interrupted"
    assert rows[fresh_id].status == "running"
    assert rows[ownerless_id].status == "running"


@pytest.mark.asyncio
async def test_tracked_generate_persists_partial_content_before_marking_cancelled():
    from quip.services.completion.service import _generate, _tracked_generate

    order: list[str] = []

    async def fake_run(self, **_kwargs):
        yield sse_event("content", {"text": "partial before cancel"})
        await asyncio.Event().wait()

    async def fake_save(*args, **_kwargs):
        await asyncio.sleep(0)
        order.append(f"saved:{args[3]}")

    async def fake_set_status(_run_id, status, _error=None, _db=None):
        order.append(f"status:{status}")

    prompt = SimpleNamespace(
        history=[],
        model=MODEL,
        api_key="test-key",
        tool_gating_enabled=False,
        search_enabled=False,
        search_mode=False,
        locale="en",
        model_info={},
        max_tokens=16384,
    )
    chat = SimpleNamespace(id=uuid4())
    user = SimpleNamespace(id=uuid4())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    chat_event = {"chat_id": str(chat.id), "message_id": str(uuid4()), "run_id": str(uuid4()), "task_kind": "chat"}

    with (
        patch("quip.services.completion.service.StreamOrchestrator.run", new=fake_run),
        patch("quip.services.completion.service.save_assistant_message", new=fake_save),
        patch("quip.services.completion.service._set_run_status", new=fake_set_status),
    ):
        frames = _generate(prompt, chat_event=chat_event, chat=chat, user=user, request=request)
        tracked = _tracked_generate(frames, uuid4(), None)
        first = await anext(tracked)
        assert "chat" in first
        second = await anext(tracked)
        assert "partial before cancel" in second
        with pytest.raises(asyncio.CancelledError):
            await tracked.athrow(asyncio.CancelledError())

    assert order == ["saved:partial before cancel", "status:cancelled"]


@pytest.mark.asyncio
async def test_get_chat_before_id_paginates_same_millisecond_and_identical_timestamps(client, auth_headers, db_session):
    created = await client.post("/api/chats", headers=auth_headers, json={"title": "Same-ms Chat"})
    other = await client.post("/api/chats", headers=auth_headers, json={"title": "Other Chat"})
    chat_id = UUID(created.json()["id"])
    other_chat_id = UUID(other.json()["id"])

    same_ms = datetime(2027, 1, 1, 12, 0, 0, 500000, tzinfo=UTC)
    sub_ms_1 = same_ms + timedelta(microseconds=100)
    sub_ms_2 = same_ms + timedelta(microseconds=900)

    # Insert 2 identical-timestamp rows and 2 sub-millisecond rows in the same ms.
    m1 = Message(chat_id=chat_id, role="user", content="m1", created_at=same_ms)
    m2 = Message(chat_id=chat_id, role="assistant", content="m2", created_at=same_ms)
    m3 = Message(chat_id=chat_id, role="user", content="m3", created_at=sub_ms_1)
    m4 = Message(chat_id=chat_id, role="assistant", content="m4", created_at=sub_ms_2)
    other_msg = Message(chat_id=other_chat_id, role="user", content="foreign", created_at=same_ms)
    db_session.add_all([m1, m2, m3, m4, other_msg])
    await db_session.commit()

    page1 = await client.get(f"/api/chats/{chat_id}?limit=2", headers=auth_headers)
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["has_more_messages"] is True
    assert [m["content"] for m in body1["messages"]] == ["m3", "m4"]

    oldest = body1["messages"][0]
    before_ms = int(datetime.fromisoformat(oldest["created_at"]).timestamp() * 1000)
    page2 = await client.get(
        f"/api/chats/{chat_id}?limit=2&before={before_ms}&before_id={oldest['id']}",
        headers=auth_headers,
    )
    assert page2.status_code == 200
    body2 = page2.json()
    assert body2["has_more_messages"] is False
    combined = body2["messages"] + body1["messages"]
    assert {m["content"] for m in combined} == {"m1", "m2", "m3", "m4"}
    assert len(combined) == 4

    invalid = await client.get(
        f"/api/chats/{chat_id}?limit=2&before_id={other_msg.id}",
        headers=auth_headers,
    )
    assert invalid.status_code == 404

    # Step through the two identical-timestamp rows one by one using before_id.
    step1 = await client.get(
        f"/api/chats/{chat_id}?limit=1&before={before_ms}&before_id={oldest['id']}",
        headers=auth_headers,
    )
    assert step1.status_code == 200
    assert step1.json()["has_more_messages"] is True
    step1_msg = step1.json()["messages"][0]
    step2 = await client.get(
        f"/api/chats/{chat_id}?limit=1&before={before_ms}&before_id={step1_msg['id']}",
        headers=auth_headers,
    )
    assert step2.status_code == 200
    assert step2.json()["has_more_messages"] is False
    step2_msg = step2.json()["messages"][0]
    assert {step1_msg["content"], step2_msg["content"]} == {"m1", "m2"}


@pytest.mark.asyncio
async def test_chat_run_heartbeat_uses_shared_runner_interval():
    from quip.services.chat_run_types import RUNNER_HEARTBEAT_INTERVAL_SECONDS, RUNNER_LEASE_TTL_SECONDS
    from quip.services.completion import service

    assert service._CHAT_RUN_HEARTBEAT_INTERVAL_SECONDS == RUNNER_HEARTBEAT_INTERVAL_SECONDS
    assert service._CHAT_RUN_HEARTBEAT_INTERVAL_SECONDS * 3 <= RUNNER_LEASE_TTL_SECONDS

    sleeps: list[float] = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 1:
            raise asyncio.CancelledError

    run_id = uuid4()
    session_factory = object()
    with (
        patch("quip.services.completion.service.asyncio.sleep", side_effect=fake_sleep),
        patch("quip.services.completion.service._refresh_runner_lease", new_callable=AsyncMock) as refresh,
    ):
        with pytest.raises(asyncio.CancelledError):
            await service._heartbeat_chat_run(session_factory, run_id, "owner-1")

    assert sleeps == [RUNNER_HEARTBEAT_INTERVAL_SECONDS, RUNNER_HEARTBEAT_INTERVAL_SECONDS]
    refresh.assert_awaited_once_with(session_factory, run_id=run_id, owner_id="owner-1")
