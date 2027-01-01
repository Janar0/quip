"""File upload/download/delete endpoints for images and documents."""

import asyncio
import hashlib
import mimetypes
import re
import shutil
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi import File as FastAPIFile
from fastapi.responses import Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from quip.core.config import get_bool_setting, get_setting
from quip.database import get_db
from quip.models.chat import Chat
from quip.models.file import DocumentChunk, File
from quip.models.user import User
from quip.services.permissions import get_current_user
from quip.services.workspaces import ensure_personal_workspace, get_workspace_for_user

UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "uploads"

IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"}
DOCUMENT_TYPES = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/epub+zip",
}
VIDEO_TYPES = {"video/mp4", "video/webm", "video/mpeg", "video/quicktime", "video/x-msvideo"}
IMAGE_MAX_BYTES = 25 * 1024 * 1024  # 25 MB
DOCUMENT_MAX_BYTES = 50 * 1024 * 1024  # 50 MB
VIDEO_MAX_BYTES = 100 * 1024 * 1024  # 100 MB
ARCHIVE_MAX_CEILING_MB = 100
UPLOAD_READ_CHUNK_BYTES = 1024 * 1024  # 1 MB
SAFE_INLINE_IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
SANDBOX_CSP = "default-src 'none'; sandbox"
ARCHIVE_TYPES = {
    "application/zip",
    "application/x-zip-compressed",
    "application/x-tar",
    "application/gzip",
    "application/x-gzip",
    "application/x-rar-compressed",
    "application/vnd.rar",
    "application/x-7z-compressed",
}

router = APIRouter(prefix="/api/files", tags=["files"])


def _classify_file(content_type: str) -> str:
    """Classify file as 'image', 'video', 'archive', or 'document'."""
    if content_type in IMAGE_TYPES or content_type.startswith("image/"):
        return "image"
    if content_type in VIDEO_TYPES or content_type.startswith("video/"):
        return "video"
    if content_type in ARCHIVE_TYPES:
        return "archive"
    if content_type in DOCUMENT_TYPES:
        return "document"
    if content_type.startswith("text/"):
        return "document"
    return "document"


def _normalize_image(data: bytes, content_type: str, max_size: int = 2 * 1024 * 1024, max_px: int = 2048) -> bytes:
    """Apply EXIF orientation and optionally resize large images."""
    if content_type == "image/svg+xml":
        return data
    is_jpeg = content_type in ("image/jpeg", "image/jpg")
    try:
        import io

        from PIL import Image, ImageOps

        img = Image.open(io.BytesIO(data))

        # Apply EXIF orientation — physically rotates pixels, strips orientation tag
        img = ImageOps.exif_transpose(img)

        # Resize if too large
        if len(data) > max_size:
            ratio = max_px / max(img.size)
            if ratio < 1:
                new_size = (int(img.size[0] * ratio), int(img.size[1] * ratio))
                img = img.resize(new_size, Image.LANCZOS)

        # Always re-encode JPEGs to strip EXIF and bake in orientation;
        # for other formats, only re-encode if resized
        if is_jpeg or len(data) > max_size:
            buf = io.BytesIO()
            fmt = "JPEG" if is_jpeg else "PNG"
            save_kwargs = {"format": fmt, "optimize": True}
            if fmt == "JPEG":
                save_kwargs["quality"] = 85
            img.save(buf, **save_kwargs)
            return buf.getvalue()

        return data
    except Exception:
        return data


def _base_mime_type(content_type: str | None) -> str:
    """Normalize a MIME header to its lowercase media type without parameters."""
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def _format_size_limit(max_bytes: int) -> str:
    if max_bytes >= 1024 * 1024 and max_bytes % (1024 * 1024) == 0:
        return f"{max_bytes // (1024 * 1024)} MB"
    return f"{max_bytes} bytes"


async def _read_bounded(upload: UploadFile, max_bytes: int, label: str = "File") -> bytes:
    """Read an uploaded file in chunks up to 1 MB and raise HTTP 413 once max_bytes is exceeded."""
    chunks: list[bytes] = []
    total = 0
    while True:
        read_size = min(UPLOAD_READ_CHUNK_BYTES, max_bytes - total + 1)
        chunk = await upload.read(read_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail=f"{label} too large (max {_format_size_limit(max_bytes)})")
        chunks.append(chunk)
    return b"".join(chunks)


def _upload_limit_for_type(file_type: str) -> tuple[int, str]:
    """Return (max_bytes, human_label) for a classified upload type."""
    if file_type == "image":
        return IMAGE_MAX_BYTES, "Image file"
    if file_type == "video":
        return VIDEO_MAX_BYTES, "Video file"
    if file_type == "archive":
        raw_archive_mb = get_setting("archive_max_mb", str(ARCHIVE_MAX_CEILING_MB))
        try:
            configured_mb = int(raw_archive_mb)
        except (TypeError, ValueError):
            configured_mb = ARCHIVE_MAX_CEILING_MB
        clamped_mb = max(1, min(configured_mb, ARCHIVE_MAX_CEILING_MB))
        return clamped_mb * 1024 * 1024, "Archive"
    return DOCUMENT_MAX_BYTES, "Document"


def _sanitize_download_filename(filename: str | None) -> tuple[str, str]:
    """Return (ascii_fallback, utf8_filename) safe for Content-Disposition headers."""
    raw = (filename or "download").replace("\\", "/")
    cleaned = "".join(ch for ch in raw if 0x20 <= ord(ch) != 0x7F)
    base = cleaned.rsplit("/", 1)[-1].strip()
    if not base or base in (".", ".."):
        return "download", "download"

    def _to_safe_ascii(part: str) -> str:
        chars: list[str] = []
        for ch in part:
            if ch.isascii() and ch not in ('"', "\\", ";"):
                chars.append(ch)
            elif ch in (" ", "\t"):
                chars.append("_")
        return re.sub(r"\s+", "_", "".join(chars)).strip(" .")

    stem, dot, ext = base.rpartition(".")
    if dot:
        ascii_stem = _to_safe_ascii(stem) or "download"
        ascii_ext = _to_safe_ascii(ext)
        ascii_name = f"{ascii_stem}.{ascii_ext}" if ascii_ext else ascii_stem
    else:
        ascii_name = _to_safe_ascii(base) or "download"
    return ascii_name, base


def _attachment_content_disposition(filename: str | None) -> str:
    """Build an RFC 6266 / RFC 5987 attachment Content-Disposition header."""
    ascii_name, utf8_name = _sanitize_download_filename(filename)
    encoded = quote(utf8_name, safe="!#$&+-.^_`|~")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


@router.post("/upload")
async def upload_files(
    files: list[UploadFile] = FastAPIFile(...),
    chat_id: UUID | None = Form(default=None),
    workspace_id: UUID | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload one or more files. Returns file metadata."""
    chat_uuid = chat_id
    workspace = None
    if chat_uuid is not None:
        chat_result = await db.execute(select(Chat).where(Chat.id == chat_uuid, Chat.user_id == user.id))
        chat = chat_result.scalar_one_or_none()
        if chat is None:
            raise HTTPException(status_code=404, detail="Chat not found")
        if chat.workspace_id is None:
            chat.workspace_id = (await ensure_personal_workspace(user, db)).id
        if workspace_id is not None and workspace_id != chat.workspace_id:
            raise HTTPException(status_code=404, detail="Chat not found in workspace")
        workspace = await get_workspace_for_user(chat.workspace_id, user.id, db)
    elif workspace_id is not None:
        workspace = await get_workspace_for_user(workspace_id, user.id, db)
    else:
        workspace = await ensure_personal_workspace(user, db)

    results = []
    user_dir = UPLOAD_DIR / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)

    pending_file_ids: list[UUID] = []

    for upload in files:
        content_type = upload.content_type or "application/octet-stream"
        file_type = _classify_file(_base_mime_type(content_type))

        # Enforce per-type upload size cap before buffering full payload
        max_bytes, limit_label = _upload_limit_for_type(file_type)
        data = await _read_bounded(upload, max_bytes, limit_label)

        # Resize large images after bounded read
        if file_type == "image":
            data = _normalize_image(data, _base_mime_type(content_type))

        # Hash for dedup
        file_hash = hashlib.sha256(data).hexdigest()

        # Create DB record
        import uuid

        file_id = uuid.uuid4()
        ext = Path(upload.filename or "file").suffix or ""
        storage_name = f"{file_id}{ext}"
        storage_path = f"{user.id}/{storage_name}"

        # Determine initial embedding status.
        # Archives go through process_file too (creates a sandbox marker chunk),
        # so they're "pending" but won't be embedded.
        if file_type == "video":
            embedding_status = "skipped"
        elif file_type == "image":
            # Standalone images: OCR them into RAG chunks if RAG is on
            embedding_status = "pending" if get_bool_setting("rag_enabled", True) else "skipped"
        elif file_type == "archive":
            embedding_status = "pending"  # marker-only processing
        elif get_bool_setting("rag_enabled", True):
            embedding_status = "pending"
        else:
            embedding_status = "skipped"

        file_record = File(
            id=file_id,
            user_id=user.id,
            workspace_id=workspace.id,
            chat_id=chat_uuid,
            filename=upload.filename or "file",
            content_type=content_type,
            size=len(data),
            file_type=file_type,
            storage_path=storage_path,
            hash=file_hash,
            embedding_status=embedding_status,
        )
        db.add(file_record)

        # Save to filesystem
        file_path = user_dir / storage_name
        file_path.write_bytes(data)

        # Copy to sandbox workspace if available
        if chat_uuid:
            try:
                from quip.services.sandbox import MAX_COPY_BYTES, sandbox_manager, sanitize_sandbox_filename
                from quip.services.skill_store import get_skill as _gsk

                _sb = _gsk("sandbox")
                if len(data) <= MAX_COPY_BYTES and sandbox_manager.available and _sb and _sb.enabled:
                    from quip.database import async_session
                    from quip.models.sandbox import Sandbox

                    async with async_session() as sdb:
                        result = await sdb.execute(select(Sandbox).where(Sandbox.user_id == user.id))
                        sandbox = result.scalar_one_or_none()
                        if sandbox:
                            await sandbox_manager.ensure_chat_dir(sandbox, str(chat_uuid))
                            safe_name = sanitize_sandbox_filename(upload.filename or "file")
                            await sandbox_manager.write_file(sandbox, str(chat_uuid), f"uploads/{safe_name}", data)
            except Exception:
                pass  # Sandbox copy is best-effort

        # Collect files that need background embedding processing
        if embedding_status == "pending":
            pending_file_ids.append(file_id)

        results.append(
            {
                "id": str(file_id),
                "filename": upload.filename or "file",
                "file_type": file_type,
                "content_type": content_type,
                "size": len(data),
                "workspace_id": str(workspace.id),
            }
        )

    await db.commit()

    # Kick off background processing AFTER commit so new sessions can see the records
    for fid in pending_file_ids:
        asyncio.create_task(_process_file_background(fid))

    return {"files": results}


async def _process_file_background(file_id: UUID):
    """Process a document file in the background (extract, chunk, embed)."""
    try:
        from quip.database import async_session

        async with async_session() as db:
            from quip.services.documents import process_file

            await process_file(file_id, db)
    except Exception as e:
        import logging

        logging.getLogger(__name__).error(f"Background file processing failed for {file_id}: {e}")


@router.get("/{file_id}")
async def get_file(
    file_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve a file owned by the authenticated user."""
    result = await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))
    file_record = result.scalar_one_or_none()
    if not file_record:
        raise HTTPException(status_code=404, detail="File not found")

    file_path = UPLOAD_DIR / file_record.storage_path
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    data = file_path.read_bytes()
    mime_type = file_record.content_type or mimetypes.guess_type(file_record.filename)[0] or "application/octet-stream"
    base_mime = _base_mime_type(mime_type)

    headers = {
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
    }
    if base_mime in SAFE_INLINE_IMAGE_TYPES:
        pass
    elif base_mime == "application/pdf":
        headers["Content-Security-Policy"] = SANDBOX_CSP
    else:
        headers["Content-Disposition"] = _attachment_content_disposition(file_record.filename)
        headers["Content-Security-Policy"] = SANDBOX_CSP

    return Response(
        content=data,
        media_type=mime_type,
        headers=headers,
    )


def cleanup_file_artifacts(file_refs: list[tuple[UUID, UUID, str]]) -> None:
    """Remove uploaded files and extracted image directories after DB commit."""
    for file_id, user_id, storage_path in file_refs:
        try:
            (UPLOAD_DIR / storage_path).unlink(missing_ok=True)
        except OSError:
            pass
        shutil.rmtree(UPLOAD_DIR / str(user_id) / "extracted" / str(file_id), ignore_errors=True)


@router.delete("/{file_id}", status_code=204)
async def delete_file(
    file_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a file and its chunks."""
    result = await db.execute(select(File).where(File.id == file_id, File.user_id == user.id))
    file_record = result.scalar_one_or_none()
    if not file_record:
        raise HTTPException(status_code=404, detail="File not found")

    file_refs = [(file_record.id, file_record.user_id, file_record.storage_path)]

    # Delete chunks
    await db.execute(delete(DocumentChunk).where(DocumentChunk.file_id == file_id))

    await db.delete(file_record)
    await db.commit()

    cleanup_file_artifacts(file_refs)
