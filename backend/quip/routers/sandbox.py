"""Sandbox file management endpoints — upload, download, list files."""

import mimetypes
import posixpath
import re
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quip.database import get_db
from quip.models.chat import Chat
from quip.models.sandbox import Sandbox
from quip.models.user import User
from quip.services.permissions import get_current_user
from quip.services.sandbox import _validate_path, sandbox_manager

router = APIRouter(prefix="/api/sandbox", tags=["sandbox"])


def _content_disposition(filename: str) -> str:
    """Build an ASCII-safe + RFC 5987 Content-Disposition header value."""
    base = posixpath.basename(filename.rstrip("/")) or "download"
    clean = re.sub(r'[\r\n"\\]+', "", base).strip() or "download"

    stem, ext = posixpath.splitext(clean)
    ascii_ext = ext.encode("ascii", "ignore").decode("ascii")
    ascii_stem = re.sub(r"[^\x20-\x7e]+", "_", stem)
    ascii_stem = re.sub(r"_+", "_", ascii_stem).strip(" ._")
    if not ascii_stem:
        ascii_stem = "download"
    ascii_fallback = f"{ascii_stem}{ascii_ext}"
    if not ascii_fallback.strip("._"):
        ascii_fallback = "download"

    encoded = quote(clean, safe="")
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"


def _candidate_sandbox_paths(chat_id: str, path: str) -> list[str]:
    """Validate path and build fallback candidates for common LLM path prefixes."""
    _validate_path(chat_id, path)

    candidates: list[str] = []
    seen: set[str] = set()

    def _add(candidate: str) -> None:
        cleaned = candidate.lstrip("/")
        if not cleaned or cleaned in seen:
            return
        _validate_path(chat_id, cleaned)
        seen.add(cleaned)
        candidates.append(cleaned)

    _add(path)
    stripped = path.lstrip("/")
    if stripped.startswith("./"):
        _add(stripped[2:])
    for prefix in ("mnt/data/", f"workspace/{chat_id}/", "workspace/"):
        if stripped.startswith(prefix):
            _add(stripped[len(prefix) :])
    return candidates


async def _get_user_sandbox(user: User, db: AsyncSession) -> Sandbox | None:
    """Get the user's sandbox if it exists."""
    result = await db.execute(select(Sandbox).where(Sandbox.user_id == user.id))
    return result.scalar_one_or_none()


async def _ensure_existing_sandbox(user: User, db: AsyncSession) -> Sandbox | None:
    """Return a running sandbox only if the user already has one."""
    sandbox = await _get_user_sandbox(user, db)
    if not sandbox:
        return None
    if not sandbox_manager.available:
        raise HTTPException(status_code=503, detail="Sandbox unavailable")
    return await sandbox_manager.get_or_create(user.id, db)


async def _verify_chat_ownership(chat_id: UUID, user: User, db: AsyncSession) -> None:
    """Verify the user owns this chat."""
    result = await db.execute(select(Chat).where(Chat.id == chat_id, Chat.user_id == user.id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Chat not found")


@router.get("/{chat_id}/files")
async def list_files(
    chat_id: UUID,
    path: str = ".",
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List files in the chat's sandbox workspace."""
    await _verify_chat_ownership(chat_id, user, db)
    sandbox = await _ensure_existing_sandbox(user, db)
    if not sandbox:
        return {"files": []}

    try:
        files = await sandbox_manager.list_files(sandbox, str(chat_id), path)
        return {"files": [{"name": f.name, "path": f.path, "size": f.size, "is_dir": f.is_dir} for f in files]}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError:
        return {"files": []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{chat_id}/file/{path:path}")
async def download_file(
    chat_id: UUID,
    path: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Download a file owned by the current session's user."""
    await _verify_chat_ownership(chat_id, user, db)
    try:
        candidates = _candidate_sandbox_paths(str(chat_id), path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    sandbox = await _ensure_existing_sandbox(user, db)
    if not sandbox:
        raise HTTPException(status_code=404, detail="Sandbox not found")

    data: bytes | None = None
    matched_path = path
    last_error: Exception | None = None
    for candidate in candidates:
        try:
            data = await sandbox_manager.read_file(sandbox, str(chat_id), candidate)
            matched_path = candidate
            break
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            last_error = e

    if data is None:
        raise HTTPException(status_code=404, detail=f"File not found: {last_error}")

    mime_type, _ = mimetypes.guess_type(matched_path)
    return Response(
        content=data,
        media_type=mime_type or "application/octet-stream",
        headers={"Content-Disposition": _content_disposition(matched_path)},
    )


@router.post("/{chat_id}/upload")
async def upload_file(
    chat_id: UUID,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a file to the chat's sandbox workspace."""
    await _verify_chat_ownership(chat_id, user, db)
    sandbox = await sandbox_manager.get_or_create(user.id, db)
    await sandbox_manager.ensure_chat_dir(sandbox, str(chat_id))

    content = await file.read()
    filename = file.filename or "uploaded_file"
    # Sanitize filename
    filename = filename.replace("/", "_").replace("\\", "_").replace("..", "_")

    try:
        await sandbox_manager.write_file(sandbox, str(chat_id), filename, content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {"status": "ok", "filename": filename, "size": len(content)}


@router.get("/{chat_id}/status")
async def sandbox_status(
    chat_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get sandbox status for the current user."""
    await _verify_chat_ownership(chat_id, user, db)
    sandbox = await _get_user_sandbox(user, db)
    if not sandbox:
        return {"status": "none", "container_name": None}

    return {
        "status": sandbox.status,
        "container_name": sandbox.container_name,
        "image_tag": sandbox.image_tag,
        "last_active_at": sandbox.last_active_at.isoformat() if sandbox.last_active_at else None,
    }


@router.delete("/{chat_id}")
async def delete_chat_workspace(
    chat_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete the chat's workspace files (not the whole sandbox)."""
    await _verify_chat_ownership(chat_id, user, db)
    sandbox = await _get_user_sandbox(user, db)
    if sandbox:
        await sandbox_manager.delete_chat_files(sandbox, str(chat_id))
    return {"status": "ok"}
