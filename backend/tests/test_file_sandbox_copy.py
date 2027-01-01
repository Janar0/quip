"""Tests for copying uploaded files into the sandbox workspace."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest


@pytest.mark.asyncio
async def test_copy_attachments_writes_to_sandbox(tmp_upload_dir):
    """Happy path: attachment metadata → sandbox_manager.copy_host_file called with right args."""
    from quip.services.completion.service import _copy_attachments_to_sandbox

    user_id = uuid4()
    fake_file_id = uuid4()
    user_dir = tmp_upload_dir / str(user_id)
    user_dir.mkdir(parents=True)
    fake_file = user_dir / f"{fake_file_id}.epub"
    fake_file.write_bytes(b"PK\x03\x04fake epub content")

    fake_user = MagicMock(id=user_id)
    fake_chat = MagicMock(id=uuid4())
    attachments = [
        {
            "file_id": str(fake_file_id),
            "filename": "osvobodit_vedmu.epub",
            "file_type": "document",
            "content_type": "application/epub+zip",
            "storage_path": f"{user_id}/{fake_file_id}.epub",
        }
    ]

    fake_sandbox = MagicMock()
    fake_skill = MagicMock(enabled=True)
    with (
        patch("quip.services.completion.service.sandbox_manager") as sm,
        patch("quip.services.completion.service.get_skill_by_name", return_value=fake_skill),
        patch("quip.services.completion.service._get_upload_dir", return_value=tmp_upload_dir),
    ):
        sm.available = True
        sm.get_or_create = AsyncMock(return_value=fake_sandbox)
        sm.ensure_chat_dir = AsyncMock()
        sm.copy_host_file = AsyncMock(return_value=True)

        await _copy_attachments_to_sandbox(fake_user, fake_chat, attachments, AsyncMock())

        sm.get_or_create.assert_awaited_once()
        sm.ensure_chat_dir.assert_awaited_once()
        sm.copy_host_file.assert_awaited_once()
        args = sm.copy_host_file.await_args.args
        assert args[1] == str(fake_chat.id)
        assert args[3] == "uploads/osvobodit_vedmu.epub"
        assert args[2].name == f"{fake_file_id}.epub"


@pytest.mark.asyncio
async def test_copy_skipped_when_sandbox_disabled():
    """sandbox skill disabled → helper exits early, no sandbox interaction."""
    from quip.services.completion.service import _copy_attachments_to_sandbox

    attachments = [{"file_id": str(uuid4()), "filename": "x.txt", "storage_path": "u/x.txt"}]

    with (
        patch("quip.services.completion.service.sandbox_manager") as sm,
        patch("quip.services.completion.service.get_skill_by_name", return_value=None),
    ):
        sm.available = True
        sm.get_or_create = AsyncMock()
        sm.copy_host_file = AsyncMock()

        await _copy_attachments_to_sandbox(MagicMock(id=uuid4()), MagicMock(id=uuid4()), attachments, AsyncMock())

        sm.get_or_create.assert_not_awaited()
        sm.copy_host_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_copy_handles_filename_collisions(tmp_upload_dir):
    """Two attachments with the same filename → second one gets a disambiguating suffix."""
    from quip.services.completion.service import _copy_attachments_to_sandbox

    user_id = uuid4()
    user_dir = tmp_upload_dir / str(user_id)
    user_dir.mkdir(parents=True)
    file_id_a = uuid4()
    file_id_b = uuid4()
    (user_dir / f"{file_id_a}.txt").write_bytes(b"a")
    (user_dir / f"{file_id_b}.txt").write_bytes(b"b")

    attachments = [
        {
            "file_id": str(file_id_a),
            "filename": "notes.txt",
            "file_type": "document",
            "content_type": "text/plain",
            "storage_path": f"{user_id}/{file_id_a}.txt",
        },
        {
            "file_id": str(file_id_b),
            "filename": "notes.txt",
            "file_type": "document",
            "content_type": "text/plain",
            "storage_path": f"{user_id}/{file_id_b}.txt",
        },
    ]

    fake_skill = MagicMock(enabled=True)
    with (
        patch("quip.services.completion.service.sandbox_manager") as sm,
        patch("quip.services.completion.service.get_skill_by_name", return_value=fake_skill),
        patch("quip.services.completion.service._get_upload_dir", return_value=tmp_upload_dir),
    ):
        sm.available = True
        sm.get_or_create = AsyncMock(return_value=MagicMock())
        sm.ensure_chat_dir = AsyncMock()
        sm.copy_host_file = AsyncMock(return_value=True)

        await _copy_attachments_to_sandbox(MagicMock(id=user_id), MagicMock(id=uuid4()), attachments, AsyncMock())

        assert sm.copy_host_file.await_count == 2
        dest_names = [call.args[3] for call in sm.copy_host_file.await_args_list]
        assert dest_names[0] == "uploads/notes.txt"
        assert dest_names[1] != "uploads/notes.txt"
        assert dest_names[1].startswith("uploads/notes_") and dest_names[1].endswith(".txt")


@pytest.mark.asyncio
async def test_copy_attachments_writes_to_uploads_subdir_and_sanitizes_traversal(tmp_upload_dir):
    from quip.services.completion.service import _copy_attachments_to_sandbox
    from quip.services.sandbox import SandboxManager

    user_id = uuid4()
    user_dir = tmp_upload_dir / str(user_id)
    user_dir.mkdir(parents=True)
    evil_id = uuid4()
    cyr_id = uuid4()
    (user_dir / f"{evil_id}.pdf").write_bytes(b"%PDF-1.4")
    (user_dir / f"{cyr_id}.docx").write_bytes(b"PK\x03\x04")

    attachments = [
        {
            "file_id": str(evil_id),
            "filename": "../../evil.pdf",
            "file_type": "document",
            "content_type": "application/pdf",
            "storage_path": f"{user_id}/{evil_id}.pdf",
        },
        {
            "file_id": str(cyr_id),
            "filename": "Отчёт.docx",
            "file_type": "document",
            "content_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "storage_path": f"{user_id}/{cyr_id}.docx",
        },
    ]

    fake_skill = MagicMock(enabled=True)
    with (
        patch("quip.services.completion.service.sandbox_manager") as sm,
        patch("quip.services.completion.service.get_skill_by_name", return_value=fake_skill),
        patch("quip.services.completion.service._get_upload_dir", return_value=tmp_upload_dir),
    ):
        sm.available = True
        sm.get_or_create = AsyncMock(return_value=MagicMock())
        sm.ensure_chat_dir = AsyncMock()
        sm.copy_host_file = AsyncMock(return_value=True)

        await _copy_attachments_to_sandbox(MagicMock(id=user_id), MagicMock(id=uuid4()), attachments, AsyncMock())

        dest_names = [call.args[3] for call in sm.copy_host_file.await_args_list]
        assert dest_names == ["uploads/evil.pdf", "uploads/Отчёт.docx"]

    # Verify 100 MB ceiling on copy_host_file (100 MB accepted, 100 MB + 1 skipped).
    manager = SandboxManager.__new__(SandboxManager)
    manager.list_files = AsyncMock(return_value=[])
    manager.write_file = AsyncMock()
    sandbox = MagicMock()

    exact_100mb = tmp_upload_dir / "exact_100mb.bin"
    with exact_100mb.open("wb") as fh:
        fh.truncate(100 * 1024 * 1024)
    over_100mb = tmp_upload_dir / "over_100mb.bin"
    with over_100mb.open("wb") as fh:
        fh.truncate(100 * 1024 * 1024 + 1)

    with patch("quip.services.sandbox.asyncio.to_thread", new=AsyncMock(return_value=b"sample")):
        accepted = await manager.copy_host_file(sandbox, "chat-1", exact_100mb, "uploads/exact.bin")
        skipped = await manager.copy_host_file(sandbox, "chat-1", over_100mb, "uploads/over.bin")

    assert accepted is True
    assert skipped is False
    manager.write_file.assert_awaited_once_with(sandbox, "chat-1", "uploads/exact.bin", b"sample")


def test_sanitize_sandbox_filename_preserves_unicode_and_blocks_traversal():
    from quip.services.sandbox import sanitize_sandbox_filename

    assert sanitize_sandbox_filename("../../evil.pdf") == "evil.pdf"
    assert sanitize_sandbox_filename("..\\..\\secret\\doc.txt") == "doc.txt"
    assert sanitize_sandbox_filename("Отчёт за 2026.docx") == "Отчёт за 2026.docx"
    assert sanitize_sandbox_filename("bad\x00name\n.pdf") == "badname.pdf"
    assert sanitize_sandbox_filename("..") == "file"
    assert sanitize_sandbox_filename(".") == "file"
    assert sanitize_sandbox_filename("") == "file"
    assert sanitize_sandbox_filename("a..b.txt") == "a_b.txt"
    assert sanitize_sandbox_filename("/etc/passwd") == "passwd"


def test_sanitize_sandbox_filename_truncates_by_utf8_bytes():
    from quip.services.sandbox import sanitize_sandbox_filename

    exact_200 = "Я" * 98 + ".pdf"
    assert len(exact_200.encode("utf-8")) == 200
    assert sanitize_sandbox_filename(exact_200) == exact_200

    over_200 = "Я" * 99 + ".pdf"
    assert sanitize_sandbox_filename(over_200) == exact_200

    for raw, expect_ext in [
        ("Я" * 150 + ".pdf", ".pdf"),
        ("a" + "Я" * 120 + ".pdf", ".pdf"),
        ("a" + "😀" * 60 + ".pdf", ".pdf"),
        ("Я" * 150, None),
        ("a." + "я" * 150, None),
    ]:
        result = sanitize_sandbox_filename(raw)
        encoded = result.encode("utf-8")
        assert len(encoded) <= 200, f"{raw!r} -> {len(encoded)} bytes"
        assert encoded.decode("utf-8") == result
        if expect_ext:
            assert result.endswith(expect_ext)
            # Headroom remains below Linux NAME_MAX (255) for collision suffixes like "_abcdef".
            assert len(encoded) + len("_abcdef") <= 255
