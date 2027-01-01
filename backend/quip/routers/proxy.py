"""Authenticated SSRF-safe image proxy for external search result images."""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from urllib.parse import urljoin

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from quip.models.user import User
from quip.services.permissions import get_current_user
from quip.services.url_security import validate_outbound_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/proxy", tags=["proxy"])

MAX_PROXY_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
PROXY_TIMEOUT = 8.0
MAX_REDIRECTS = 5
ALLOWED_IMAGE_MIMES = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/gif",
        "image/avif",
    }
)
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_FETCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "image/avif,image/webp,image/png,image/jpeg,image/gif,*/*;q=0.8",
    "Accept-Encoding": "identity",
}
_RESPONSE_HEADERS = {
    "Cache-Control": "private, max-age=3600",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}

_CACHE_MAX_ENTRIES = 128
_CACHE_MAX_TOTAL_BYTES = 32 * 1024 * 1024  # 32 MB
_CACHE_TTL = 1800  # 30 min
_image_cache: OrderedDict[tuple[str, str], tuple[float, bytes, str]] = OrderedDict()
_image_cache_bytes = 0


class _InvalidImageUrlError(ValueError):
    """Raised when an image URL or redirect target fails outbound validation."""


class _OversizedImageError(Exception):
    """Raised when an upstream image exceeds MAX_PROXY_IMAGE_BYTES."""


class _ImageFetchError(Exception):
    """Raised when an upstream image cannot be fetched or fails MIME verification."""


def clear_image_cache() -> None:
    """Clear the in-memory image proxy LRU cache."""
    global _image_cache_bytes
    _image_cache.clear()
    _image_cache_bytes = 0


def _cache_get(key: tuple[str, str]) -> tuple[bytes, str] | None:
    global _image_cache_bytes
    entry = _image_cache.get(key)
    if entry is None:
        return None
    ts, data, mime = entry
    if time.monotonic() - ts > _CACHE_TTL:
        _image_cache.pop(key, None)
        _image_cache_bytes -= len(data)
        return None
    _image_cache.move_to_end(key)
    return data, mime


def _cache_put(key: tuple[str, str], data: bytes, mime: str) -> None:
    global _image_cache_bytes
    size = len(data)
    if size > _CACHE_MAX_TOTAL_BYTES:
        return

    now = time.monotonic()
    expired_keys = [k for k, (ts, _d, _m) in _image_cache.items() if now - ts > _CACHE_TTL]
    for k in expired_keys:
        _ts, old_data, _m = _image_cache.pop(k)
        _image_cache_bytes -= len(old_data)

    existing = _image_cache.pop(key, None)
    if existing is not None:
        _image_cache_bytes -= len(existing[1])

    while _image_cache and (
        len(_image_cache) >= _CACHE_MAX_ENTRIES or _image_cache_bytes + size > _CACHE_MAX_TOTAL_BYTES
    ):
        _k, (_ts, old_data, _m) = _image_cache.popitem(last=False)
        _image_cache_bytes -= len(old_data)

    _image_cache[key] = (now, data, mime)
    _image_cache_bytes += size


def _sniff_image_mime(header: bytes) -> str | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if len(header) >= 12 and header[4:8] == b"ftyp" and header[8:12] in {b"avif", b"avis"}:
        return "image/avif"
    return None


def _normalize_mime(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


async def _fetch_image(url: str) -> tuple[bytes, str]:
    """Validate URL + redirects, enforce raster MIME allowlist and 5 MB streaming cap."""
    try:
        current_url = await validate_outbound_url(url)
    except ValueError as exc:
        raise _InvalidImageUrlError(str(exc)) from exc

    async with httpx.AsyncClient(timeout=PROXY_TIMEOUT, trust_env=False) as client:
        for redirect_count in range(MAX_REDIRECTS + 1):
            try:
                async with client.stream(
                    "GET",
                    current_url,
                    follow_redirects=False,
                    headers=_FETCH_HEADERS,
                ) as response:
                    location = response.headers.get("location")
                    if response.status_code in _REDIRECT_STATUSES and location:
                        if redirect_count >= MAX_REDIRECTS:
                            raise _ImageFetchError("Too many redirects")
                        next_url = urljoin(str(response.url), location)
                        try:
                            current_url = await validate_outbound_url(next_url)
                        except ValueError as exc:
                            raise _InvalidImageUrlError(str(exc)) from exc
                        continue

                    if response.status_code >= 400:
                        raise _ImageFetchError(f"Upstream returned HTTP {response.status_code}")

                    content_length = response.headers.get("content-length", "").strip()
                    if content_length.isdigit() and int(content_length) > MAX_PROXY_IMAGE_BYTES:
                        raise _OversizedImageError("Image exceeds 5 MB size limit")

                    raw_mime = _normalize_mime(response.headers.get("content-type", ""))
                    needs_sniff = raw_mime in {"", "application/octet-stream"}
                    if not needs_sniff and raw_mime not in ALLOWED_IMAGE_MIMES:
                        raise _ImageFetchError(f"Unsupported content type: {raw_mime}")

                    buf = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if len(buf) + len(chunk) > MAX_PROXY_IMAGE_BYTES:
                            raise _OversizedImageError("Image exceeds 5 MB size limit")
                        buf.extend(chunk)

                    if not buf:
                        raise _ImageFetchError("Empty image response")

                    mime = _sniff_image_mime(bytes(buf[:32])) if needs_sniff else raw_mime
                    if mime not in ALLOWED_IMAGE_MIMES:
                        raise _ImageFetchError("Could not verify raster image type")

                    return bytes(buf), mime
            except (_InvalidImageUrlError, _OversizedImageError, _ImageFetchError):
                raise
            except httpx.HTTPError as exc:
                raise _ImageFetchError(f"Image fetch failed ({type(exc).__name__})") from exc

    raise _ImageFetchError("Too many redirects")


def _image_response(data: bytes, mime: str) -> Response:
    return Response(content=data, media_type=mime, headers=_RESPONSE_HEADERS)


@router.get("/image")
async def proxy_image(
    url: str = Query(..., min_length=1),
    fallback: str | None = Query(default=None),
    _user: User = Depends(get_current_user),
) -> Response:
    """Proxy an external raster image with auth, SSRF protection, size cap, and LRU caching."""
    primary_url = url.strip()
    fallback_url = (fallback or "").strip()
    if fallback_url == primary_url:
        fallback_url = ""

    cache_key = (primary_url, fallback_url)
    cached = _cache_get(cache_key)
    if cached is not None:
        return _image_response(*cached)

    candidates = [primary_url] + ([fallback_url] if fallback_url else [])
    last_error: Exception | None = None

    for idx, candidate in enumerate(candidates):
        try:
            data, mime = await _fetch_image(candidate)
            _cache_put(cache_key, data, mime)
            return _image_response(data, mime)
        except _InvalidImageUrlError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (_OversizedImageError, _ImageFetchError) as exc:
            last_error = exc
            if idx + 1 < len(candidates):
                logger.debug("Image proxy primary failed (%s), trying fallback", exc)
                continue

    if isinstance(last_error, _OversizedImageError):
        raise HTTPException(status_code=413, detail=str(last_error))
    raise HTTPException(status_code=502, detail=str(last_error or "Failed to fetch image"))
