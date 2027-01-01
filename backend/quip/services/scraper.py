"""Web page content extraction — local-first bs4/lxml & PyMuPDF with Jina fallback."""

from __future__ import annotations

import asyncio
import html
import logging
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

from quip.core.config import get_setting
from quip.services.skill_store import get_skill_setting
from quip.services.url_security import validate_outbound_url

logger = logging.getLogger(__name__)

JINA_TIMEOUT = 15.0
DIRECT_TIMEOUT = 10.0
DEFAULT_MAX_CHARS = 15000
MAX_HTML_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_PDF_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_JINA_BYTES = 5 * 1024 * 1024  # 5 MB
MIN_DIRECT_HTML_CHARS = 200
MAX_REDIRECTS = 5
_STREAM_CHUNK_SIZE = 65536
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_TEXT_MIMES = frozenset({"text/plain", "text/markdown", "application/json"})
_HTML_MIMES = frozenset({"text/html", "application/xhtml+xml"})
_BINARY_MIME_PREFIXES = ("image/", "audio/", "video/", "font/")
_BINARY_MIMES = frozenset(
    {
        "application/zip",
        "application/gzip",
        "application/x-gzip",
        "application/x-tar",
        "application/x-bzip2",
        "application/x-xz",
        "application/x-7z-compressed",
        "application/x-rar-compressed",
        "application/wasm",
        "application/x-executable",
        "application/x-msdownload",
    }
)
_BOILERPLATE_SELECTOR = (
    "script, style, noscript, svg, iframe, nav, footer, aside, header, form, "
    '[role="navigation"], [role="banner"], [role="contentinfo"], [aria-hidden="true"]'
)
_BLOCK_TAGS = frozenset({"p", "blockquote", "table", "ul", "ol", "hr"})
_SOFT_BLOCK_TAGS = frozenset({"div", "section", "article", "main"})
_FETCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "identity",
}


class _OutboundUrlError(ValueError):
    """Raised when an initial URL or redirect target fails outbound validation."""


class _OversizedResponseError(ValueError):
    """Raised when an upstream response exceeds its streaming byte cap."""


class _UnsupportedMediaError(ValueError):
    """Raised when an upstream response has an unsupported binary media type."""


@dataclass
class ReadUrlResult:
    url: str
    title: str
    content: str
    source: str  # "direct_html" | "direct_pdf" | "direct_text" | "jina"


def _normalize_mime(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


def _truncate(text: str, max_chars: int) -> str:
    if len(text) > max_chars:
        return text[:max_chars] + "\n\n... (truncated)"
    return text


def _collapse_inline_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _normalize_extracted_text(text: str) -> str:
    text = html.unescape(text)
    lines = text.splitlines()
    normalized: list[str] = []
    in_fence = False
    for line in lines:
        if line.strip() == "```":
            in_fence = not in_fence
            normalized.append("```")
            continue
        if in_fence:
            normalized.append(line.rstrip())
        else:
            cleaned = re.sub(r"[ \t\f\v\xa0]+", " ", line).strip()
            normalized.append(cleaned)
    joined = "\n".join(normalized)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def _render_html_node(node, out: list[str]) -> None:
    if type(node) is NavigableString:
        text = re.sub(r"\s+", " ", str(node))
        if text:
            out.append(text)
        return
    if not isinstance(node, Tag):
        return

    name = (node.name or "").lower()
    if name == "br":
        out.append("\n")
        return
    if name == "pre":
        code_text = node.get_text().strip("\r\n")
        if code_text:
            out.append(f"\n\n```\n{code_text}\n```\n\n")
        return
    if name == "code":
        code_text = node.get_text()
        if code_text:
            out.append(f"`{code_text}`")
        return
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        heading = _collapse_inline_ws(node.get_text(" ", strip=True))
        if heading:
            level = int(name[1])
            out.append(f"\n\n{'#' * level} {heading}\n\n")
        return
    if name == "li":
        item_parts: list[str] = []
        for child in node.children:
            _render_html_node(child, item_parts)
        item_text = _collapse_inline_ws("".join(item_parts))
        if item_text:
            out.append(f"\n- {item_text}\n")
        return
    if name == "tr":
        cells = [_collapse_inline_ws(cell.get_text(" ", strip=True)) for cell in node.find_all(["th", "td"])]
        cells = [cell for cell in cells if cell]
        if cells:
            out.append(f"\n{' | '.join(cells)}\n")
        return

    if name in _BLOCK_TAGS:
        out.append("\n\n")
        for child in node.children:
            _render_html_node(child, out)
        out.append("\n\n")
        return
    if name in _SOFT_BLOCK_TAGS:
        out.append("\n")
        for child in node.children:
            _render_html_node(child, out)
        out.append("\n")
        return

    for child in node.children:
        _render_html_node(child, out)


def _extract_html_sync(raw: bytes | str, max_chars: int) -> tuple[str, str]:
    soup = BeautifulSoup(raw, "lxml")

    title = ""
    if soup.title is not None:
        title = _collapse_inline_ws(html.unescape(soup.title.get_text(" ", strip=True)))
    if not title:
        og_title = soup.find("meta", attrs={"property": "og:title"})
        if isinstance(og_title, Tag):
            title = _collapse_inline_ws(html.unescape(str(og_title.get("content") or "")))
    if not title:
        first_h1 = soup.find("h1")
        if isinstance(first_h1, Tag):
            title = _collapse_inline_ws(html.unescape(first_h1.get_text(" ", strip=True)))

    if soup.head is not None:
        soup.head.decompose()

    for el in soup.select(_BOILERPLATE_SELECTOR):
        if getattr(el, "attrs", None) is not None and not getattr(el, "decomposed", False):
            el.decompose()

    container = None
    for selector in ("article", "main", '[role="main"]', "body"):
        candidate = soup.select_one(selector)
        if candidate is not None and candidate.get_text(strip=True):
            container = candidate
            break
    if container is None:
        if soup.body is not None:
            return title, ""
        container = soup

    parts: list[str] = []
    _render_html_node(container, parts)
    content = _truncate(_normalize_extracted_text("".join(parts)), max_chars)
    return title, content


def _extract_pdf_sync(raw: bytes, url: str, max_chars: int) -> tuple[str, str]:
    import fitz  # pymupdf

    parts: list[str] = []
    total_chars = 0
    with fitz.open(stream=raw, filetype="pdf") as doc:
        meta_title = (doc.metadata or {}).get("title") or ""
        title = _collapse_inline_ws(str(meta_title))
        for page_num, page in enumerate(doc, start=1):
            page_text = (page.get_text("text") or "").strip()
            if not page_text:
                continue
            block = f"--- Page {page_num} ---\n{page_text}"
            parts.append(block)
            total_chars += len(block) + 2
            if total_chars > max_chars:
                break

    if not title:
        title = unquote(PurePosixPath(urlsplit(url).path).name)
    content = _truncate("\n\n".join(parts).strip(), max_chars)
    return title, content


def _split_jina_title(text: str) -> tuple[str, str]:
    lines = text.splitlines()
    title = ""
    body_start = 0
    saw_header = False
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if saw_header:
                body_start = idx + 1
                continue
            break
        if stripped.startswith("Title:"):
            if not title:
                title = _collapse_inline_ws(stripped[6:])
            saw_header = True
            body_start = idx + 1
            continue
        if stripped.startswith(("URL Source:", "Published Time:")):
            saw_header = True
            body_start = idx + 1
            continue
        if stripped == "Markdown Content:" and saw_header:
            body_start = idx + 1
            break
        break
    if saw_header:
        body = "\n".join(lines[body_start:]).strip()
        return title, body or text
    return title, text


def _check_content_length(content_length: str, limit: int, limit_label: str) -> None:
    stripped = content_length.strip()
    if stripped.isdigit() and int(stripped) > limit:
        raise _OversizedResponseError(f"Response exceeds {limit_label} size limit")


async def _read_bounded_bytes(response: httpx.Response, *, limit: int, limit_label: str) -> bytes:
    _check_content_length(response.headers.get("content-length", ""), limit, limit_label)
    buf = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=_STREAM_CHUNK_SIZE):
        if not chunk:
            continue
        if len(buf) + len(chunk) > limit:
            raise _OversizedResponseError(f"Response exceeds {limit_label} size limit")
        buf.extend(chunk)
    return bytes(buf)


def _is_unsupported_binary_mime(raw_mime: str) -> bool:
    return raw_mime.startswith(_BINARY_MIME_PREFIXES) or raw_mime in _BINARY_MIMES


async def _read_direct_bytes(response: httpx.Response, raw_mime: str) -> bytes:
    content_length = response.headers.get("content-length", "")
    if _is_unsupported_binary_mime(raw_mime):
        raise _UnsupportedMediaError(f"Unsupported binary content type: {raw_mime}")
    if raw_mime == "application/pdf":
        return await _read_bounded_bytes(response, limit=MAX_PDF_BYTES, limit_label="15 MB")
    if raw_mime in _HTML_MIMES or raw_mime in _TEXT_MIMES:
        return await _read_bounded_bytes(response, limit=MAX_HTML_BYTES, limit_label="5 MB")

    # Unknown MIME: cap upfront at PDF ceiling; reject non-PDF octet-stream early and tighten others to 5 MB.
    _check_content_length(content_length, MAX_PDF_BYTES, "15 MB")
    effective_limit: int | None = None
    limit_label = "15 MB"
    buf = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=_STREAM_CHUNK_SIZE):
        if not chunk:
            continue
        if effective_limit is None:
            prefix = (bytes(buf) + chunk)[:5]
            if len(prefix) >= 5:
                if prefix.startswith(b"%PDF-"):
                    effective_limit = MAX_PDF_BYTES
                    limit_label = "15 MB"
                elif raw_mime == "application/octet-stream":
                    raise _UnsupportedMediaError("Unsupported binary content type: application/octet-stream")
                else:
                    effective_limit = MAX_HTML_BYTES
                    limit_label = "5 MB"
                _check_content_length(content_length, effective_limit, limit_label)
            elif raw_mime == "application/octet-stream" and not b"%PDF-".startswith(prefix):
                raise _UnsupportedMediaError("Unsupported binary content type: application/octet-stream")

        current_limit = effective_limit if effective_limit is not None else MAX_PDF_BYTES
        if len(buf) + len(chunk) > current_limit:
            raise _OversizedResponseError(f"Response exceeds {limit_label} size limit")
        buf.extend(chunk)
    if raw_mime == "application/octet-stream" and not buf.startswith(b"%PDF-"):
        raise _UnsupportedMediaError("Unsupported binary content type: application/octet-stream")
    return bytes(buf)


def _decode_with_charset(raw_bytes: bytes, charset: str | None, *, fallback_raw: bool = False) -> bytes | str:
    if charset:
        try:
            return raw_bytes.decode(charset, errors="replace")
        except LookupError:
            pass
    if fallback_raw:
        return raw_bytes
    return raw_bytes.decode("utf-8", errors="replace")


async def _validate_target(url: str) -> str:
    try:
        return await validate_outbound_url(url)
    except ValueError as exc:
        raise _OutboundUrlError(str(exc)) from exc


async def _direct_fetch_rich(url: str, max_chars: int) -> ReadUrlResult:
    """Fetch a public URL via bounded streaming and extract HTML, PDF, or text locally."""
    current_url = await _validate_target(url)

    async with httpx.AsyncClient(timeout=DIRECT_TIMEOUT, follow_redirects=False, trust_env=False) as client:
        for redirect_count in range(MAX_REDIRECTS + 1):
            async with client.stream(
                "GET",
                current_url,
                follow_redirects=False,
                headers=_FETCH_HEADERS,
            ) as response:
                location = response.headers.get("location")
                if response.status_code in _REDIRECT_STATUSES and location:
                    if redirect_count >= MAX_REDIRECTS:
                        raise RuntimeError("Too many redirects")
                    next_url = urljoin(str(response.url), location)
                    current_url = await _validate_target(next_url)
                    continue

                response.raise_for_status()
                final_url = str(response.url)
                raw_mime = _normalize_mime(response.headers.get("content-type", ""))
                charset = response.charset_encoding
                raw_bytes = await _read_direct_bytes(response, raw_mime)
                break
        else:
            raise RuntimeError("Too many redirects")

    if raw_mime == "application/pdf" or raw_bytes.startswith(b"%PDF-"):
        title, content = await asyncio.to_thread(_extract_pdf_sync, raw_bytes, final_url, max_chars)
        return ReadUrlResult(url=final_url, title=title, content=content, source="direct_pdf")

    if raw_mime in _TEXT_MIMES:
        decoded = _decode_with_charset(raw_bytes, charset)
        assert isinstance(decoded, str)
        title = unquote(PurePosixPath(urlsplit(final_url).path).name)
        return ReadUrlResult(
            url=final_url,
            title=title,
            content=_truncate(decoded.strip(), max_chars),
            source="direct_text",
        )

    html_input = _decode_with_charset(raw_bytes, charset, fallback_raw=True)
    title, content = await asyncio.to_thread(_extract_html_sync, html_input, max_chars)
    return ReadUrlResult(url=final_url, title=title, content=content, source="direct_html")


async def _direct_fetch(url: str, max_chars: int) -> str:
    """Backward-compatible helper returning only extracted text from direct fetch."""
    return (await _direct_fetch_rich(url, max_chars)).content


async def _jina_reader(url: str, max_chars: int) -> str:
    """Use Jina Reader API as a fallback for JS-heavy or blocked pages."""
    api_key = str(get_skill_setting("web_search", "jina_api_key", "") or get_setting("jina_api_key", "") or "").strip()
    headers = {
        "Accept": "text/markdown",
        "X-No-Cache": "true",
        "Accept-Encoding": "identity",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async with httpx.AsyncClient(timeout=JINA_TIMEOUT, follow_redirects=False, trust_env=False) as client:
        async with client.stream(
            "GET",
            f"https://r.jina.ai/{url}",
            follow_redirects=False,
            headers=headers,
        ) as response:
            if response.status_code in _REDIRECT_STATUSES:
                raise RuntimeError(f"Unexpected redirect from Jina Reader ({response.status_code})")
            response.raise_for_status()
            raw_bytes = await _read_bounded_bytes(response, limit=MAX_JINA_BYTES, limit_label="5 MB")

    text = raw_bytes.decode("utf-8", errors="replace").strip()
    return _truncate(text, max_chars)


async def read_url_with_meta(url: str, max_chars: int = DEFAULT_MAX_CHARS) -> ReadUrlResult:
    """Fetch URL content locally first (HTML/PDF/text), falling back to Jina Reader."""
    url = await _validate_target(url)
    direct_result: ReadUrlResult | None = None
    direct_error: Exception | None = None

    try:
        direct_result = await _direct_fetch_rich(url, max_chars)
        if direct_result.source != "direct_html" and direct_result.content:
            return direct_result
        if direct_result.source == "direct_html" and len(direct_result.content) >= MIN_DIRECT_HTML_CHARS:
            return direct_result
        logger.info(
            "Direct fetch for %s yielded short/empty %s (%d chars), trying Jina Reader",
            url,
            direct_result.source,
            len(direct_result.content),
        )
    except (_OutboundUrlError, _OversizedResponseError, _UnsupportedMediaError):
        raise
    except Exception as exc:
        direct_error = exc
        logger.info("Direct fetch failed for %s: %s, trying Jina Reader", url, exc)

    try:
        jina_raw = await _jina_reader(url, max_chars)
        jina_title, jina_body = _split_jina_title(jina_raw)
        final_url = direct_result.url if direct_result is not None else url
        title = jina_title or (direct_result.title if direct_result is not None else "")
        return ReadUrlResult(
            url=final_url,
            title=title,
            content=_truncate(jina_body, max_chars),
            source="jina",
        )
    except _OversizedResponseError:
        raise
    except Exception as jina_exc:
        if direct_result is not None and direct_result.content:
            logger.info("Jina fallback failed for %s (%s), returning short direct content", url, jina_exc)
            return direct_result
        logger.warning("Jina Reader also failed for %s (direct error: %s): %s", url, direct_error, jina_exc)
        raise RuntimeError("Page retrieval failed: both direct fetch and Jina Reader were unsuccessful.") from jina_exc


async def read_url(url: str, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """Backward-compatible wrapper returning extracted page content text."""
    return (await read_url_with_meta(url, max_chars)).content
