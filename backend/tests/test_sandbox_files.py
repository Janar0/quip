"""Tests for sandbox file download, path normalization, file tracking, and prompts."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from quip.models.chat import Chat
from quip.models.sandbox import Sandbox
from quip.models.user import User
from quip.services import skill_store
from quip.services.completion.prompt import PromptBuilder
from quip.services.sandbox import FileInfo, SandboxManager
from quip.services.tools import execute_tool_call


async def _create_chat_and_sandbox(db_session, *, status: str = "running"):
    result = await db_session.execute(select(User).where(User.username == "testuser"))
    user = result.scalar_one()
    chat = Chat(user_id=user.id, title="Sandbox chat")
    db_session.add(chat)
    await db_session.flush()
    sandbox = Sandbox(
        user_id=user.id,
        container_name=f"quip-sandbox-{user.id.hex}",
        volume_name=f"quip-sandbox-vol-{user.id.hex}",
        container_id="container-1",
        status=status,
    )
    db_session.add(sandbox)
    await db_session.commit()
    return user, chat, sandbox


@pytest.mark.asyncio
async def test_download_unicode_filename_sets_rfc5987_content_disposition(
    client, auth_headers, db_session, monkeypatch
):
    import quip.routers.sandbox as sandbox_router

    _user, chat, sandbox = await _create_chat_and_sandbox(db_session)
    filename = "Подготовка к контрольной — Модуль II, семинары 6–11.docx"
    payload = b"PK\x03\x04docx-bytes"

    monkeypatch.setattr(sandbox_router.sandbox_manager, "_available", True)
    monkeypatch.setattr(sandbox_router.sandbox_manager, "get_or_create", AsyncMock(return_value=sandbox))
    read_mock = AsyncMock(return_value=payload)
    monkeypatch.setattr(sandbox_router.sandbox_manager, "read_file", read_mock)

    res = await client.get(f"/api/sandbox/{chat.id}/file/{filename}", headers=auth_headers)

    assert res.status_code == 200
    assert res.content == payload
    cd = res.headers["content-disposition"]
    cd.encode("latin-1")
    assert 'filename="' in cd
    assert '.docx"' in cd
    assert "filename*=UTF-8''" in cd
    assert "%D0%9F%D0%BE%D0%B4%D0%B3%D0%BE%D1%82%D0%BE%D0%B2%D0%BA%D0%B0" in cd

    res_pure_cyrillic = await client.get(f"/api/sandbox/{chat.id}/file/Отчёт.docx", headers=auth_headers)
    assert res_pure_cyrillic.status_code == 200
    assert 'filename="download.docx"' in res_pure_cyrillic.headers["content-disposition"]


@pytest.mark.asyncio
async def test_download_falls_back_from_mnt_data_and_workspace_prefixes(client, auth_headers, db_session, monkeypatch):
    import quip.routers.sandbox as sandbox_router

    _user, chat, sandbox = await _create_chat_and_sandbox(db_session)

    async def fake_read(_sb, _chat_id, path):
        if path == "report.docx":
            return b"ok-bytes"
        raise FileNotFoundError(path)

    monkeypatch.setattr(sandbox_router.sandbox_manager, "_available", True)
    monkeypatch.setattr(sandbox_router.sandbox_manager, "get_or_create", AsyncMock(return_value=sandbox))
    monkeypatch.setattr(sandbox_router.sandbox_manager, "read_file", fake_read)

    res1 = await client.get(f"/api/sandbox/{chat.id}/file/mnt/data/report.docx", headers=auth_headers)
    assert res1.status_code == 200
    assert res1.content == b"ok-bytes"

    res2 = await client.get(f"/api/sandbox/{chat.id}/file/workspace/{chat.id}/report.docx", headers=auth_headers)
    assert res2.status_code == 200
    assert res2.content == b"ok-bytes"

    res_traversal = await client.get(
        f"/api/sandbox/{chat.id}/file/mnt/data/%2e%2e/%2e%2e/%2e%2e/etc/passwd",
        headers=auth_headers,
    )
    assert res_traversal.status_code == 400


@pytest.mark.asyncio
async def test_download_and_list_revive_stopped_sandbox(client, auth_headers, db_session, monkeypatch):
    import quip.routers.sandbox as sandbox_router

    user, chat, stopped = await _create_chat_and_sandbox(db_session, status="stopped")
    revived = Sandbox(
        user_id=user.id,
        container_name=stopped.container_name,
        volume_name=stopped.volume_name,
        container_id="container-new",
        status="running",
    )

    get_or_create_mock = AsyncMock(return_value=revived)
    monkeypatch.setattr(sandbox_router.sandbox_manager, "_available", True)
    monkeypatch.setattr(sandbox_router.sandbox_manager, "get_or_create", get_or_create_mock)
    monkeypatch.setattr(sandbox_router.sandbox_manager, "read_file", AsyncMock(return_value=b"data"))
    monkeypatch.setattr(
        sandbox_router.sandbox_manager,
        "list_files",
        AsyncMock(return_value=[FileInfo(name="out.pdf", path="out.pdf", size=4, is_dir=False)]),
    )

    list_res = await client.get(f"/api/sandbox/{chat.id}/files", headers=auth_headers)
    assert list_res.status_code == 200
    assert list_res.json()["files"] == [{"name": "out.pdf", "path": "out.pdf", "size": 4, "is_dir": False}]

    dl_res = await client.get(f"/api/sandbox/{chat.id}/file/out.pdf", headers=auth_headers)
    assert dl_res.status_code == 200
    assert dl_res.content == b"data"
    assert get_or_create_mock.await_count == 2


@pytest.mark.asyncio
async def test_sandbox_write_file_creates_parent_dirs_and_reports_files_created(monkeypatch):
    monkeypatch.setitem(
        skill_store._skills_cache,
        "sandbox",
        SimpleNamespace(
            id="sandbox",
            name="sandbox",
            description="Sandbox",
            category="tool",
            enabled=True,
            is_internal=False,
            is_builtin=True,
        ),
    )
    manager = SandboxManager.__new__(SandboxManager)
    manager._execution_locks = {}
    manager._network_enabled_containers = set()
    manager._available = True
    manager._exec = AsyncMock(return_value={"stdout": "", "stderr": "", "exit_code": 0})
    manager._write_file_raw = AsyncMock()
    sandbox = SimpleNamespace(id=uuid4(), user_id=uuid4(), container_name="sandbox")

    raw = await execute_tool_call(
        manager,
        sandbox,
        "chat-1",
        "sandbox_write_file",
        json.dumps({"path": "/nested/notes.md", "content": "# Hi"}),
    )
    payload = json.loads(raw)

    assert payload == {"status": "ok", "path": "nested/notes.md", "files_created": ["nested/notes.md"]}
    manager._exec.assert_awaited_once()
    assert "mkdir -p /workspace/chat-1/nested" in manager._exec.await_args.args[1]
    manager._write_file_raw.assert_awaited_once_with(sandbox, "/workspace/chat-1/nested/notes.md", b"# Hi")


@pytest.mark.asyncio
async def test_execute_detects_nested_and_overwritten_files():
    manager = SandboxManager.__new__(SandboxManager)
    manager._execution_locks = {}
    manager._network_enabled_containers = set()
    manager._write_file_raw = AsyncMock()
    manager._list_raw = AsyncMock(
        side_effect=[
            {"existing.docx": ("100", "1000.0"), "unchanged.txt": ("10", "900.0")},
            {
                "existing.docx": ("250", "1005.0"),
                "unchanged.txt": ("10", "900.0"),
                "sub/report.pdf": ("512", "1006.0"),
            },
        ]
    )
    manager._exec = AsyncMock(
        side_effect=[
            {"stdout": "ok", "stderr": "", "exit_code": 0},
            {"stdout": "", "stderr": "", "exit_code": 0},
        ]
    )
    sandbox = SimpleNamespace(id=uuid4(), user_id=uuid4(), container_name="sandbox")

    result = await manager.execute(sandbox, "chat-1", "print('ok')", "python")
    assert result.files_created == ["existing.docx", "sub/report.pdf"]


def test_prompt_builder_reflects_sandbox_availability(monkeypatch):
    for sid in ("image_generation", "music_generation"):
        monkeypatch.setitem(
            skill_store._skills_cache,
            sid,
            SimpleNamespace(
                id=sid,
                name=sid,
                description=sid,
                category="tool",
                enabled=True,
                is_internal=False,
                is_builtin=True,
            ),
        )
    prompt_on = PromptBuilder.build(
        tool_gating_enabled=True,
        locale="ru",
        location=None,
        search_enabled=False,
        search_mode=False,
        sandbox_available=True,
    )
    assert "sandbox" in prompt_on
    assert "Never fabricate `sandbox:/`" in prompt_on

    prompt_off = PromptBuilder.build(
        tool_gating_enabled=True,
        locale="ru",
        location=None,
        search_enabled=False,
        search_mode=False,
        sandbox_available=False,
    )
    assert "Some capabilities (image_generation, music_generation)" in prompt_off
    assert "Sandbox file execution is unavailable" in prompt_off
