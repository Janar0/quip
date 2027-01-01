"""Unit and streaming-safety tests for local-first read_url extraction."""

from __future__ import annotations

import json
import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import fitz
import httpx
import pytest

from quip.core.config import _settings, set_setting
from quip.services import scraper, skill_store
from quip.services.tools import execute_tool_call

_PUBLIC_DNS = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


def _make_mock_async_client(handler):
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    return factory


class _CountingByteStream(httpx.AsyncByteStream):
    def __init__(self, first_chunk: bytes, chunk_size: int, total_chunks: int):
        self._first_chunk = first_chunk
        self._chunk_size = chunk_size
        self._total_chunks = total_chunks
        self.chunks_read = 0
        self.closed = False

    async def __aiter__(self):
        for idx in range(self._total_chunks):
            self.chunks_read += 1
            if idx == 0:
                yield self._first_chunk
            else:
                yield b"a" * self._chunk_size

    async def aclose(self):
        self.closed = True


def _build_pdf_bytes(pages: list[str], title: str | None = None) -> bytes:
    with fitz.open() as doc:
        if title:
            doc.set_metadata({"title": title})
        for text in pages:
            page = doc.new_page()
            page.insert_text((72, 72), text)
        return doc.tobytes()


@pytest.mark.asyncio
async def test_direct_html_strips_boilerplate_unescapes_entities_and_extracts_title():
    padding = "Additional readable sentence content. " * 10
    html = (
        "<!doctype html><html><head>"
        "<title>Clean &amp; Crisp</title>"
        "</head><body>"
        "<header><nav>Menu Junk</nav></header>"
        "<script>bad()</script>"
        "<style>.hidden { display: none; }</style>"
        "<aside>Sidebar Junk</aside>"
        '<div role="navigation">Nav Role Junk</div>'
        '<div aria-hidden="true">Aria Hidden Junk</div>'
        "<article>"
        "<h1>Heading</h1>"
        f"<p>Body&nbsp;text &amp; more {padding}</p>"
        "<ul><li>First item</li><li>Second item</li></ul>"
        "<pre>def greet():\n    return 'hi'</pre>"
        "</article>"
        "<footer>Copyright Junk</footer>"
        "</body></html>"
    )
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            content=html.encode("utf-8"),
        )

    mock_jina = AsyncMock(side_effect=AssertionError("Jina should not be called for rich direct HTML"))
    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
        patch("quip.services.scraper._jina_reader", new=mock_jina),
    ):
        result = await scraper.read_url_with_meta("https://example.test/article")

    mock_jina.assert_not_awaited()
    assert captured_headers.get("accept-encoding") == "identity"
    assert result.url == "https://example.test/article"
    assert result.source == "direct_html"
    assert result.title == "Clean & Crisp"
    assert "Body text & more" in result.content
    assert "# Heading" in result.content
    assert "- First item" in result.content
    assert "def greet():\n    return 'hi'" in result.content
    for forbidden in ("Menu Junk", "Copyright Junk", "bad()", "Sidebar Junk", "Nav Role Junk", "Aria Hidden Junk"):
        assert forbidden not in result.content


@pytest.mark.asyncio
async def test_direct_html_title_falls_back_to_og_title_and_h1():
    og_html = (
        "<html><head>"
        '<meta property="og:title" content="OG &amp; Title">'
        "</head><body><main><p>" + ("Readable content word. " * 20) + "</p></main></body></html>"
    )
    h1_html = (
        "<html><body><header><h1>Header Heading</h1></header>"
        "<main><p>" + ("Readable content word. " * 20) + "</p></main></body></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = og_html if request.url.path == "/og" else h1_html
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=body.encode("utf-8"))

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        og_result = await scraper.read_url_with_meta("https://example.test/og")
        h1_result = await scraper.read_url_with_meta("https://example.test/h1")

    assert og_result.title == "OG & Title"
    assert h1_result.title == "Header Heading"


@pytest.mark.asyncio
async def test_direct_pdf_extracts_text_via_pymupdf():
    pdf_bytes = _build_pdf_bytes(
        ["Hello PyMuPDF page one!", "Second page content " + ("x" * 100)],
        title="Quarterly Report",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        content_type = "application/octet-stream" if request.url.path == "/sniff" else "application/pdf"
        return httpx.Response(200, headers={"Content-Type": content_type}, content=pdf_bytes)

    mock_jina = AsyncMock(side_effect=AssertionError("Jina should not be called for direct PDF"))
    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
        patch("quip.services.scraper._jina_reader", new=mock_jina),
    ):
        result = await scraper.read_url_with_meta("https://example.test/report.pdf")
        sniff_result = await scraper.read_url_with_meta("https://example.test/sniff")
        short_result = await scraper.read_url_with_meta("https://example.test/report.pdf", max_chars=45)

    mock_jina.assert_not_awaited()
    assert result.source == "direct_pdf"
    assert result.title == "Quarterly Report"
    assert "--- Page 1 ---" in result.content
    assert "Hello PyMuPDF page one!" in result.content
    assert "--- Page 2 ---" in result.content
    assert sniff_result.source == "direct_pdf"
    assert "Hello PyMuPDF page one!" in sniff_result.content
    assert len(short_result.content) <= 70
    assert "truncated" in short_result.content


@pytest.mark.asyncio
async def test_direct_plain_text_skips_jina_fallback():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "text/plain; charset=utf-8"},
            content=b"Short plain note.",
        )

    mock_jina = AsyncMock(side_effect=AssertionError("Jina should not be called for non-empty plain text"))
    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
        patch("quip.services.scraper._jina_reader", new=mock_jina),
    ):
        result = await scraper.read_url_with_meta("https://example.test/note.txt")

    mock_jina.assert_not_awaited()
    assert result.source == "direct_text"
    assert result.content == "Short plain note."


@pytest.mark.asyncio
async def test_spa_empty_html_triggers_jina_fallback_with_optional_api_key(monkeypatch):
    monkeypatch.setitem(
        skill_store._skills_cache,
        "web_search",
        SimpleNamespace(
            id="web_search",
            settings={"jina_api_key": "secret-jina-token"},
            settings_schema=[],
        ),
    )
    jina_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "r.jina.ai":
            jina_headers.update(dict(request.headers))
            return httpx.Response(
                200,
                headers={"Content-Type": "text/markdown"},
                content=(
                    b"Title: SPA Loaded\n\n"
                    b"URL Source: https://spa.example.test/\n\n"
                    b"Markdown Content:\nRendered SPA content."
                ),
            )
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            content=b'<html><body><div id="root"></div></body></html>',
        )

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        result = await scraper.read_url_with_meta("https://spa.example.test/")

    assert jina_headers.get("authorization") == "Bearer secret-jina-token"
    assert jina_headers.get("accept") == "text/markdown"
    assert jina_headers.get("x-no-cache") == "true"
    assert jina_headers.get("accept-encoding") == "identity"
    assert result.source == "jina"
    assert result.title == "SPA Loaded"
    assert "Rendered SPA content." in result.content


@pytest.mark.asyncio
async def test_jina_fallback_uses_global_config_key_when_skill_key_empty(monkeypatch):
    monkeypatch.setitem(
        skill_store._skills_cache,
        "web_search",
        SimpleNamespace(id="web_search", settings={"jina_api_key": ""}, settings_schema=[]),
    )
    monkeypatch.setitem(_settings, "jina_api_key", "")
    set_setting("jina_api_key", "global-jina-token")
    jina_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "r.jina.ai":
            jina_headers.update(dict(request.headers))
            return httpx.Response(200, content=b"Title: From Global\n\nContent here.")
        return httpx.Response(403, content=b"Forbidden")

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        result = await scraper.read_url_with_meta("https://blocked.example.test/")

    assert jina_headers.get("authorization") == "Bearer global-jina-token"
    assert result.source == "jina"
    assert result.title == "From Global"


@pytest.mark.asyncio
async def test_short_direct_text_returned_when_jina_also_fails():
    short_text = "Fifty chars of real short direct page content here"
    assert len(short_text) == 50

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "r.jina.ai":
            return httpx.Response(429, content=b"Rate limited")
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            content=f"<html><title>Short</title><body><p>{short_text}</p></body></html>".encode(),
        )

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        result = await scraper.read_url_with_meta("https://short.example.test/")

    assert result.source == "direct_html"
    assert result.title == "Short"
    assert result.content == short_text


@pytest.mark.asyncio
async def test_empty_body_spa_shell_does_not_leak_head_title_as_content():
    spa_html = (
        b"<html><head><title>SPA App</title></head>"
        b'<body><div id="root"></div><noscript>Enable JS</noscript></body></html>'
    )

    def handler_jina_fails(request: httpx.Request) -> httpx.Response:
        if request.url.host == "r.jina.ai":
            return httpx.Response(429, content=b"Rate limited")
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=spa_html)

    def handler_jina_succeeds(request: httpx.Request) -> httpx.Response:
        if request.url.host == "r.jina.ai":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/markdown"},
                content=b"Rendered dashboard metrics.",
            )
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=spa_html)

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler_jina_fails)),
    ):
        with pytest.raises(RuntimeError, match="Page retrieval failed"):
            await scraper.read_url_with_meta("https://spa-empty.example.test/")

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler_jina_succeeds)),
    ):
        result = await scraper.read_url_with_meta("https://spa-empty.example.test/")

    assert result.source == "jina"
    assert result.title == "SPA App"
    assert result.content == "Rendered dashboard metrics."


@pytest.mark.asyncio
async def test_oversized_response_rejected_without_unbounded_buffering():
    html_chunk = 256 * 1024  # 20 chunks == 5 MiB
    html_stream = _CountingByteStream(b"<html><body>" + (b"x" * (html_chunk - 12)), html_chunk, 40)
    pdf_chunk = 512 * 1024  # 30 chunks == 15 MiB
    pdf_stream = _CountingByteStream(b"%PDF-1.7\n" + (b"x" * (pdf_chunk - 9)), pdf_chunk, 45)
    jina_stream = _CountingByteStream(b"x" * html_chunk, html_chunk, 40)
    seen_accept_encoding: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_accept_encoding[request.url.host + request.url.path] = request.headers.get("accept-encoding")
        if request.url.host == "r.jina.ai":
            return httpx.Response(200, headers={"Content-Type": "text/markdown"}, stream=jina_stream)
        if request.url.path == "/huge.pdf":
            return httpx.Response(200, headers={"Content-Type": "application/pdf"}, stream=pdf_stream)
        if request.url.path == "/redirect-private":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})
        return httpx.Response(200, headers={"Content-Type": "text/html"}, stream=html_stream)

    mock_jina = AsyncMock(side_effect=AssertionError("Jina must not be called on oversized or SSRF errors"))
    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        with patch("quip.services.scraper._jina_reader", new=mock_jina):
            with pytest.raises(ValueError, match="5 MB"):
                await scraper.read_url_with_meta("https://example.test/huge.html")
            with pytest.raises(ValueError, match="15 MB"):
                await scraper.read_url_with_meta("https://example.test/huge.pdf")
            with pytest.raises(ValueError, match="non-public"):
                await scraper.read_url_with_meta("http://10.0.0.1/secret")
            with pytest.raises(ValueError, match="non-public"):
                await scraper.read_url_with_meta("https://example.test/redirect-private")

        with pytest.raises(ValueError, match="5 MB"):
            await scraper._jina_reader("https://example.test/huge-jina", max_chars=5000)

    mock_jina.assert_not_awaited()
    assert seen_accept_encoding["example.test/huge.html"] == "identity"
    assert seen_accept_encoding["example.test/huge.pdf"] == "identity"
    assert seen_accept_encoding["r.jina.ai/https://example.test/huge-jina"] == "identity"
    assert html_stream.chunks_read == 21
    assert html_stream.closed is True
    assert pdf_stream.chunks_read == 31
    assert pdf_stream.closed is True
    assert jina_stream.chunks_read == 21
    assert jina_stream.closed is True


@pytest.mark.asyncio
async def test_execute_tool_call_read_url_returns_url_title_content():
    fake = scraper.ReadUrlResult(
        url="https://example.test/final",
        title="Example Page",
        content="Clean extracted body.",
        source="direct_html",
    )
    with patch("quip.services.scraper.read_url_with_meta", new=AsyncMock(return_value=fake)) as mock_read:
        raw = await execute_tool_call(
            None,
            None,
            "chat-id",
            "read_url",
            json.dumps({"url": "https://example.test/start"}),
        )

    mock_read.assert_awaited_once_with("https://example.test/start")
    assert json.loads(raw) == {
        "url": "https://example.test/final",
        "title": "Example Page",
        "content": "Clean extracted body.",
    }


@pytest.mark.asyncio
async def test_binary_mimes_and_non_pdf_octet_stream_fail_without_bs4_or_jina():
    octet_stream = _CountingByteStream(b"\x89PNG\r\n\x1a\n" + (b"x" * (65536 - 8)), 65536, 20)
    short_octet_stream = _CountingByteStream(b"PK", 1, 1)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/pic.png":
            return httpx.Response(200, headers={"Content-Type": "image/png"}, content=b"\x89PNG\r\n\x1a\nbinary")
        if path == "/archive.zip":
            return httpx.Response(200, headers={"Content-Type": "application/zip"}, content=b"PK\x03\x04zipdata")
        if path == "/blob.bin":
            return httpx.Response(200, headers={"Content-Type": "application/octet-stream"}, stream=octet_stream)
        if path == "/tiny.bin":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/octet-stream"},
                stream=short_octet_stream,
            )
        return httpx.Response(404)

    mock_bs4 = patch("quip.services.scraper.BeautifulSoup", side_effect=AssertionError("BeautifulSoup must not run"))
    mock_jina = AsyncMock(side_effect=AssertionError("Jina must not run for unsupported binary media"))

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
        mock_bs4,
        patch("quip.services.scraper._jina_reader", new=mock_jina),
    ):
        for url in (
            "https://example.test/pic.png",
            "https://example.test/archive.zip",
            "https://example.test/blob.bin",
            "https://example.test/tiny.bin",
        ):
            with pytest.raises(scraper._UnsupportedMediaError):
                await scraper.read_url_with_meta(url)

    mock_jina.assert_not_awaited()
    assert octet_stream.chunks_read == 1
    assert octet_stream.closed is True
    assert short_octet_stream.chunks_read == 1
    assert short_octet_stream.closed is True


@pytest.mark.asyncio
async def test_scraper_httpx_clients_disable_trust_env():
    seen_trust_env: list[bool | None] = []
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "r.jina.ai":
            return httpx.Response(200, headers={"Content-Type": "text/markdown"}, content=b"Fallback body")
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<html><body></body></html>")

    def factory(*args, **kwargs):
        seen_trust_env.append(kwargs.get("trust_env"))
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    with (
        patch("quip.services.url_security.socket.getaddrinfo", return_value=_PUBLIC_DNS),
        patch("quip.services.scraper.httpx.AsyncClient", side_effect=factory),
    ):
        result = await scraper.read_url_with_meta("https://example.test/empty")

    assert result.source == "jina"
    assert seen_trust_env == [False, False]
