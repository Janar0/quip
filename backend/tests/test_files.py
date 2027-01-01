"""Tests for file upload, download, and delete endpoints."""

import io
from io import BytesIO
from unittest.mock import AsyncMock, patch

import pytest

from quip.core.config import set_setting
from quip.models.user import User
from quip.services.auth import create_access_token


def _png_bytes():
    """Create a minimal 1x1 PNG."""
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (1, 1), "red").save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_upload_image(client, auth_headers, tmp_upload_dir):
    """Upload PNG → response has file_type=image, file exists on disk."""
    set_setting("rag_enabled", "false")
    png = _png_bytes()

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("test.png", png, "image/png"))],
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data["files"]) == 1
    f = data["files"][0]
    assert f["file_type"] == "image"
    assert f["filename"] == "test.png"
    assert f["content_type"] == "image/png"
    assert f["size"] > 0

    # Verify file written to disk
    user_dirs = list(tmp_upload_dir.iterdir())
    assert len(user_dirs) == 1


@pytest.mark.asyncio
async def test_upload_document(client, auth_headers, tmp_upload_dir):
    """Upload text file → classified as document."""
    set_setting("rag_enabled", "false")

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("notes.txt", b"Hello world", "text/plain"))],
    )
    assert res.status_code == 200
    f = res.json()["files"][0]
    assert f["file_type"] == "document"
    assert f["filename"] == "notes.txt"


@pytest.mark.asyncio
async def test_upload_multiple_files(client, auth_headers, tmp_upload_dir):
    """Upload image + document at once → both returned."""
    set_setting("rag_enabled", "false")

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[
            ("files", ("a.png", _png_bytes(), "image/png")),
            ("files", ("b.txt", b"some text", "text/plain")),
        ],
    )
    assert res.status_code == 200
    files = res.json()["files"]
    assert len(files) == 2
    assert {f["file_type"] for f in files} == {"image", "document"}


@pytest.mark.asyncio
async def test_download_file(client, auth_headers, tmp_upload_dir):
    """Upload then download with authenticated headers."""
    set_setting("rag_enabled", "false")
    png = _png_bytes()

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("photo.png", png, "image/png"))],
    )
    file_id = res.json()["files"][0]["id"]

    res = await client.get(f"/api/files/{file_id}", headers=auth_headers)
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert len(res.content) == len(png)


@pytest.mark.asyncio
async def test_delete_file(client, auth_headers, tmp_upload_dir):
    """Upload then delete → 204, file no longer accessible."""
    set_setting("rag_enabled", "false")

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("temp.txt", b"delete me", "text/plain"))],
    )
    file_id = res.json()["files"][0]["id"]

    res = await client.delete(f"/api/files/{file_id}", headers=auth_headers)
    assert res.status_code == 204

    # Can't download anymore
    res = await client.get(f"/api/files/{file_id}", headers=auth_headers)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_delete_file_removes_upload_and_extracted_dir(client, auth_headers, tmp_upload_dir):
    """Deleting a file removes both the stored upload and its extracted images directory."""
    set_setting("rag_enabled", "false")

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("doc.txt", b"delete me", "text/plain"))],
    )
    assert res.status_code == 200
    file_id = res.json()["files"][0]["id"]
    user_dirs = list(tmp_upload_dir.iterdir())
    assert len(user_dirs) == 1
    user_dir = user_dirs[0]

    extracted_dir = user_dir / "extracted" / file_id
    extracted_dir.mkdir(parents=True, exist_ok=True)
    (extracted_dir / "img_1.png").write_bytes(b"png")

    res = await client.delete(f"/api/files/{file_id}", headers=auth_headers)
    assert res.status_code == 204

    assert not (user_dir / f"{file_id}.txt").exists()
    assert not extracted_dir.exists()


@pytest.mark.asyncio
async def test_upload_requires_auth(client, tmp_upload_dir):
    """Upload without auth → 401."""
    res = await client.post(
        "/api/files/upload",
        files=[("files", ("x.png", b"fake", "image/png"))],
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_upload_rejects_another_users_chat(
    client,
    auth_headers,
    db_session,
    tmp_upload_dir,
):
    """A file cannot be attached to a chat owned by another user."""
    chat_res = await client.post(
        "/api/chats",
        headers=auth_headers,
        json={"title": "Owner chat"},
    )
    assert chat_res.status_code == 201

    attacker = User(
        email="attacker-files@test.dev",
        username="attacker-files",
        name="Attacker",
        role="user",
    )
    db_session.add(attacker)
    await db_session.commit()
    attacker_headers = {"Authorization": f"Bearer {create_access_token(str(attacker.id), attacker.role)}"}

    res = await client.post(
        "/api/files/upload",
        headers=attacker_headers,
        data={"chat_id": chat_res.json()["id"]},
        files=[("files", ("stolen.txt", b"not allowed", "text/plain"))],
    )

    assert res.status_code == 404
    assert not tmp_upload_dir.exists() or not any(tmp_upload_dir.iterdir())


@pytest.mark.asyncio
async def test_document_upload_triggers_background_processing(client, auth_headers, tmp_upload_dir):
    """RAG enabled + document → background embedding task is spawned."""
    set_setting("rag_enabled", "true")

    with patch("quip.routers.files._process_file_background", new_callable=AsyncMock) as mock_bg:
        res = await client.post(
            "/api/files/upload",
            headers=auth_headers,
            files=[("files", ("doc.txt", b"Embed this text", "text/plain"))],
        )
    assert res.status_code == 200
    mock_bg.assert_called_once()


@pytest.mark.asyncio
async def test_image_upload_triggers_ocr_when_rag_enabled(client, auth_headers, tmp_upload_dir):
    """Image uploads route through background OCR so the extracted text is searchable."""
    set_setting("rag_enabled", "true")

    with patch("quip.routers.files._process_file_background", new_callable=AsyncMock) as mock_bg:
        res = await client.post(
            "/api/files/upload",
            headers=auth_headers,
            files=[("files", ("img.png", _png_bytes(), "image/png"))],
        )
    assert res.status_code == 200
    mock_bg.assert_called_once()


def _jpeg_with_exif_orientation(width=2, height=1, orientation=6):
    """Create a JPEG with EXIF orientation tag (6 = 90° CW → stored WxH displays as HxW)."""
    import io
    import struct

    from PIL import Image

    img = Image.new("RGB", (width, height), "blue")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    jpeg_data = buf.getvalue()

    # Build minimal EXIF with orientation tag
    # EXIF structure: APP1 marker + Tiff header + IFD with orientation
    ifd_entry = struct.pack(">HHII", 0x0112, 3, 1, (orientation << 16))  # Tag, SHORT, count=1, value
    ifd = struct.pack(">H", 1) + ifd_entry + struct.pack(">I", 0)  # 1 entry + next IFD offset
    tiff = b"MM" + struct.pack(">HI", 42, 8) + ifd  # Big-endian TIFF header + IFD
    exif_payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(exif_payload) + 2) + exif_payload

    # Insert APP1 after SOI marker (first 2 bytes)
    return jpeg_data[:2] + app1 + jpeg_data[2:]


@pytest.mark.asyncio
async def test_upload_applies_exif_orientation(client, auth_headers, tmp_upload_dir):
    """JPEG with EXIF orientation 6 (90° CW) → stored file has swapped dimensions."""
    set_setting("rag_enabled", "false")

    # Create 2x1 JPEG with orientation=6 → should become 1x2 after transpose
    jpeg_data = _jpeg_with_exif_orientation(width=2, height=1, orientation=6)

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("rotated.jpg", jpeg_data, "image/jpeg"))],
    )
    assert res.status_code == 200
    file_id = res.json()["files"][0]["id"]

    # Download and check dimensions
    res = await client.get(f"/api/files/{file_id}", headers=auth_headers)
    assert res.status_code == 200

    from PIL import Image

    img = Image.open(io.BytesIO(res.content))
    # After EXIF transpose of orientation 6: width and height should be swapped
    assert img.size[0] == 1, f"Expected width=1 after 90° rotation, got {img.size[0]}"
    assert img.size[1] == 2, f"Expected height=2 after 90° rotation, got {img.size[1]}"


@pytest.mark.asyncio
async def test_html_and_svg_served_as_attachment_with_nosniff_and_sandbox_csp(client, auth_headers, tmp_upload_dir):
    """Active/non-raster types are forced to attachment + nosniff + sandbox CSP; safe rasters allow inline."""
    set_setting("rag_enabled", "false")

    upload_res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[
            ("files", ("evil.html", b"<script>alert(1)</script>", "text/html")),
            ("files", ("../../evil.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")),
            ("files", ("отчет.html", b"<h1>Hi</h1>", "text/html; charset=utf-8")),
            ("files", ('bad"\r\nX-Injected: 1.js', b"alert(1)", "application/javascript")),
            ("files", ("safe.png", _png_bytes(), "image/png")),
            ("files", ("doc.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")),
        ],
    )
    assert upload_res.status_code == 200
    uploaded = upload_res.json()["files"]

    html_res = await client.get(f"/api/files/{uploaded[0]['id']}", headers=auth_headers)
    assert html_res.status_code == 200
    assert html_res.headers["x-content-type-options"] == "nosniff"
    assert html_res.headers["content-disposition"].startswith("attachment")
    assert "sandbox" in html_res.headers["content-security-policy"]

    svg_res = await client.get(f"/api/files/{uploaded[1]['id']}", headers=auth_headers)
    assert svg_res.status_code == 200
    assert svg_res.headers["x-content-type-options"] == "nosniff"
    svg_cd = svg_res.headers["content-disposition"]
    assert svg_cd.startswith("attachment")
    assert ".." not in svg_cd
    assert 'filename="evil.svg"' in svg_cd
    assert "filename*=UTF-8''evil.svg" in svg_cd
    assert "sandbox" in svg_res.headers["content-security-policy"]

    cyrillic_res = await client.get(f"/api/files/{uploaded[2]['id']}", headers=auth_headers)
    assert cyrillic_res.status_code == 200
    assert cyrillic_res.headers["x-content-type-options"] == "nosniff"
    cyr_cd = cyrillic_res.headers["content-disposition"]
    assert cyr_cd.startswith("attachment")
    assert 'filename="download.html"' in cyr_cd
    assert "filename*=UTF-8''%D0%BE%D1%82%D1%87%D0%B5%D1%82.html" in cyr_cd
    assert "sandbox" in cyrillic_res.headers["content-security-policy"]

    js_res = await client.get(f"/api/files/{uploaded[3]['id']}", headers=auth_headers)
    assert js_res.status_code == 200
    assert js_res.headers["x-content-type-options"] == "nosniff"
    assert "x-injected" not in {k.lower() for k in js_res.headers.keys()}
    js_cd = js_res.headers["content-disposition"]
    assert js_cd.startswith("attachment")
    assert "\r" not in js_cd and "\n" not in js_cd
    assert "sandbox" in js_res.headers["content-security-policy"]

    png_res = await client.get(f"/api/files/{uploaded[4]['id']}", headers=auth_headers)
    assert png_res.status_code == 200
    assert png_res.headers["x-content-type-options"] == "nosniff"
    assert "content-disposition" not in png_res.headers

    pdf_res = await client.get(f"/api/files/{uploaded[5]['id']}", headers=auth_headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["x-content-type-options"] == "nosniff"
    assert "content-disposition" not in pdf_res.headers
    assert "sandbox" in pdf_res.headers["content-security-policy"]


@pytest.mark.asyncio
async def test_oversized_document_rejected_with_413(client, auth_headers, tmp_upload_dir, monkeypatch):
    """Documents exceeding DOCUMENT_MAX_BYTES return HTTP 413 without buffering past the cap."""
    from fastapi import HTTPException

    import quip.routers.files as files_mod

    set_setting("rag_enabled", "false")
    monkeypatch.setattr(files_mod, "DOCUMENT_MAX_BYTES", 1024)

    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("big.txt", b"x" * 2048, "text/plain"))],
    )
    assert res.status_code == 413

    # Verify _read_bounded stops reading once max_bytes is exceeded
    class CountingUpload:
        def __init__(self, payload: bytes):
            self._payload = payload
            self._pos = 0
            self.bytes_read = 0

        async def read(self, size: int = -1) -> bytes:
            if size < 0:
                chunk = self._payload[self._pos :]
            else:
                chunk = self._payload[self._pos : self._pos + size]
            self._pos += len(chunk)
            self.bytes_read += len(chunk)
            return chunk

    reader = CountingUpload(b"z" * (5 * 1024 * 1024))
    with pytest.raises(HTTPException) as exc_info:
        await files_mod._read_bounded(reader, 1024)
    assert exc_info.value.status_code == 413
    assert reader.bytes_read <= 1025


@pytest.mark.asyncio
async def test_archive_max_mb_ceiling_aligned_at_100mb(client, auth_headers, tmp_upload_dir, monkeypatch):
    """Admin defaults/validates archive_max_mb to 100 MB, and files router clamps higher DB values to 100 MB."""
    import quip.routers.files as files_mod

    settings_res = await client.get("/api/admin/settings", headers=auth_headers)
    assert settings_res.status_code == 200
    assert settings_res.json()["archive_max_mb"] == 100

    bad_res = await client.put("/api/admin/settings", headers=auth_headers, json={"archive_max_mb": 150})
    assert bad_res.status_code in (400, 422)

    set_setting("archive_max_mb", "200")
    clamped_res = await client.get("/api/admin/settings", headers=auth_headers)
    assert clamped_res.status_code == 200
    assert clamped_res.json()["archive_max_mb"] == 100

    # Verify files.py enforces ARCHIVE_MAX_CEILING_MB even if setting is higher than 100
    assert files_mod.ARCHIVE_MAX_CEILING_MB == 100
    seen_limits: list[int] = []
    orig_read_bounded = files_mod._read_bounded

    async def spy_read_bounded(upload, max_bytes, *args, **kwargs):
        seen_limits.append(max_bytes)
        return await orig_read_bounded(upload, max_bytes, *args, **kwargs)

    monkeypatch.setattr(files_mod, "_read_bounded", spy_read_bounded)
    res = await client.post(
        "/api/files/upload",
        headers=auth_headers,
        files=[("files", ("tiny.zip", b"PK\x05\x06" + b"\x00" * 18, "application/zip"))],
    )
    assert res.status_code == 200
    assert seen_limits == [100 * 1024 * 1024]
