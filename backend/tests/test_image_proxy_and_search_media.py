"""Tests for /api/proxy/image, SearXNG image reliability, and universal image collection."""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from quip.core.config import set_setting
from quip.providers.openrouter import StreamChunk, ToolCallDelta, UsageInfo
from quip.services import skill_store
from quip.services.search import ImageResult, SearchResponse, SearchResult, web_search


@pytest.fixture(autouse=True)
def _clear_proxy_and_search_caches():
    from quip.services.search import _search_cache

    _search_cache.clear()
    try:
        from quip.routers.proxy import clear_image_cache

        clear_image_cache()
    except ImportError:
        pass
    yield
    _search_cache.clear()
    try:
        from quip.routers.proxy import clear_image_cache

        clear_image_cache()
    except ImportError:
        pass


def _enable_web_search(monkeypatch):
    set_setting("openrouter_api_key", "test-key")
    set_setting("search_enabled", "true")
    set_setting("search_provider", "tavily")
    set_setting("rag_enabled", "false")
    set_setting("artifacts_enabled", "false")
    set_setting("sandbox_enabled", "false")
    monkeypatch.setitem(
        skill_store._skills_cache,
        "web_search",
        SimpleNamespace(
            id="web_search",
            name="web_search",
            description="Search the web",
            category="tool",
            enabled=True,
            is_internal=False,
            is_builtin=True,
        ),
    )


def _save_with_request_session():
    from quip.database import get_db
    from quip.main import app

    db_override = app.dependency_overrides[get_db]

    @asynccontextmanager
    async def save_session():
        session_generator = db_override()
        try:
            yield await anext(session_generator)
        finally:
            await session_generator.aclose()

    return save_session


def _parse_events(body: str) -> list[tuple[str, dict]]:
    events = []
    for frame in body.split("\n\n"):
        lines = frame.splitlines()
        if not lines or not lines[0].startswith("event: "):
            continue
        event_name = lines[0][7:]
        data = next((line[6:] for line in lines[1:] if line.startswith("data: ")), None)
        if data is not None:
            events.append((event_name, json.loads(data)))
    return events


def _fake_public_dns(host, port, type=None):
    import socket

    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


def _make_mock_async_client(handler):
    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=transport, *args, **kwargs)

    return factory


@pytest.mark.asyncio
async def test_proxy_image_requires_auth(client):
    res = await client.get("/api/proxy/image", params={"url": "https://example.com/a.jpg"})
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_proxy_image_blocks_ssrf_and_redirect_to_private_ip(client, auth_headers):
    res_loopback = await client.get(
        "/api/proxy/image",
        params={"url": "http://127.0.0.1/a.png"},
        headers=auth_headers,
    )
    assert res_loopback.status_code in {400, 502}

    res_metadata = await client.get(
        "/api/proxy/image",
        params={"url": "http://169.254.169.254/a.png"},
        headers=auth_headers,
    )
    assert res_metadata.status_code in {400, 502}

    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if str(request.url) == "https://public.test/a":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/secret.png"})
        return httpx.Response(200, headers={"Content-Type": "image/png"}, content=b"\x89PNG\r\n\x1a\nsecret")

    with (
        patch("quip.services.url_security.socket.getaddrinfo", side_effect=_fake_public_dns),
        patch("quip.routers.proxy.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        res_redirect = await client.get(
            "/api/proxy/image",
            params={"url": "https://public.test/a"},
            headers=auth_headers,
        )

    assert res_redirect.status_code in {400, 502}
    assert requested_urls == ["https://public.test/a"]


@pytest.mark.asyncio
async def test_proxy_image_rejects_svg_html_and_oversized_body(client, auth_headers):
    oversized = b"\x89PNG\r\n\x1a\n" + (b"x" * (5 * 1024 * 1024))

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/evil.svg":
            return httpx.Response(
                200,
                headers={"Content-Type": "image/svg+xml"},
                content=b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            )
        if path == "/page.html":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                content=b"<html><body>not an image</body></html>",
            )
        if path == "/huge.png":
            return httpx.Response(
                200,
                headers={"Content-Type": "image/png"},
                content=oversized,
            )
        return httpx.Response(404)

    with (
        patch("quip.services.url_security.socket.getaddrinfo", side_effect=_fake_public_dns),
        patch("quip.routers.proxy.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        res_svg = await client.get(
            "/api/proxy/image",
            params={"url": "https://cdn.example.test/evil.svg"},
            headers=auth_headers,
        )
        res_html = await client.get(
            "/api/proxy/image",
            params={"url": "https://cdn.example.test/page.html"},
            headers=auth_headers,
        )
        res_huge = await client.get(
            "/api/proxy/image",
            params={"url": "https://cdn.example.test/huge.png"},
            headers=auth_headers,
        )

    assert res_svg.status_code == 502
    assert b"<svg" not in res_svg.content
    assert res_html.status_code == 502
    assert b"<html" not in res_html.content
    assert res_huge.status_code in {413, 502}


@pytest.mark.asyncio
async def test_proxy_image_aborts_streaming_oversized_body_without_content_length(client, auth_headers):
    chunk_size = 256 * 1024  # 256 KiB; 20 chunks == 5 MiB
    total_chunks = 40
    captured_accept_encoding: str | None = None

    class CountingImageStream(httpx.AsyncByteStream):
        def __init__(self):
            self.chunks_read = 0
            self.closed = False

        async def __aiter__(self):
            for idx in range(total_chunks):
                self.chunks_read += 1
                if idx == 0:
                    yield b"\x89PNG\r\n\x1a\n" + (b"a" * (chunk_size - 8))
                else:
                    yield b"a" * chunk_size

        async def aclose(self):
            self.closed = True

    stream = CountingImageStream()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_accept_encoding
        captured_accept_encoding = request.headers.get("accept-encoding")
        response = httpx.Response(200, headers={"Content-Type": "image/png"}, stream=stream)
        assert "content-length" not in response.headers
        return response

    with (
        patch("quip.services.url_security.socket.getaddrinfo", side_effect=_fake_public_dns),
        patch("quip.routers.proxy.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        res = await client.get(
            "/api/proxy/image",
            params={"url": "https://cdn.example.test/stream-huge.png"},
            headers=auth_headers,
        )

    assert res.status_code == 413
    assert captured_accept_encoding == "identity"
    assert stream.chunks_read == 21
    assert stream.chunks_read < total_chunks
    assert stream.closed is True


@pytest.mark.asyncio
async def test_proxy_image_falls_back_to_thumbnail_and_caches_with_security_headers(client, auth_headers):
    jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url == "https://primary.example.test/photo.jpg":
            return httpx.Response(403, content=b"forbidden")
        if url == "https://thumb.example.test/thumb.jpg":
            return httpx.Response(200, headers={"Content-Type": "application/octet-stream"}, content=jpeg_bytes)
        return httpx.Response(404)

    with (
        patch("quip.services.url_security.socket.getaddrinfo", side_effect=_fake_public_dns),
        patch("quip.routers.proxy.httpx.AsyncClient", side_effect=_make_mock_async_client(handler)),
    ):
        res1 = await client.get(
            "/api/proxy/image",
            params={
                "url": "https://primary.example.test/photo.jpg",
                "fallback": "https://thumb.example.test/thumb.jpg",
            },
            headers=auth_headers,
        )
        res2 = await client.get(
            "/api/proxy/image",
            params={
                "url": "https://primary.example.test/photo.jpg",
                "fallback": "https://thumb.example.test/thumb.jpg",
            },
            headers=auth_headers,
        )

    assert res1.status_code == 200
    assert res1.content == jpeg_bytes
    assert res1.headers["content-type"] == "image/jpeg"
    assert res1.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in res1.headers["content-security-policy"]
    assert res1.headers["cache-control"] == "private, max-age=3600"

    assert res2.status_code == 200
    assert res2.content == jpeg_bytes
    assert calls == [
        "https://primary.example.test/photo.jpg",
        "https://thumb.example.test/thumb.jpg",
    ]


@pytest.mark.asyncio
async def test_searxng_images_omits_hardcoded_engines_and_preserves_thumbnail_src():
    set_setting("search_provider", "searxng")
    set_setting("searxng_url", "http://localhost:8080")
    captured_image_params: dict = {}

    text_response = MagicMock()
    text_response.raise_for_status = MagicMock()
    text_response.json.return_value = {
        "results": [{"title": "Page", "url": "https://example.com/page", "content": "Snippet"}]
    }

    image_response = MagicMock()
    image_response.raise_for_status = MagicMock()
    image_response.json.return_value = {
        "results": [
            {
                "img_src": "https://cdn.example.com/full.jpg",
                "thumbnail_src": "https://cdn.example.com/thumb.jpg",
                "url": "https://example.com/gallery",
                "title": "Full with thumb",
            },
            {
                "thumbnail_src": "https://cdn.example.com/only-thumb.jpg",
                "url": "https://example.com/thumb-only",
                "title": "Thumb only",
            },
        ]
    }

    async def mock_get(_url, params):
        if params.get("categories") == "images":
            captured_image_params.update(params)
            return image_response
        return text_response

    with patch("quip.services.search.httpx.AsyncClient") as MockClient:
        instance = AsyncMock()
        instance.get.side_effect = mock_get
        instance.__aenter__ = AsyncMock(return_value=instance)
        instance.__aexit__ = AsyncMock(return_value=False)
        MockClient.return_value = instance

        response = await web_search("mountain landscape", include_images=True)

    assert "engines" not in captured_image_params
    assert len(response.images) == 2
    assert response.images[0].img_src == "https://cdn.example.com/full.jpg"
    assert response.images[0].thumbnail_src == "https://cdn.example.com/thumb.jpg"
    assert response.images[1].img_src == "https://cdn.example.com/only-thumb.jpg"
    assert response.images[1].thumbnail_src == ""


@pytest.mark.asyncio
async def test_normal_chat_web_search_collects_search_images_and_annotates_image_index(
    client, auth_headers, monkeypatch
):
    _enable_web_search(monkeypatch)
    provider_calls = 0
    round_two_messages: list[dict] = []

    async def mock_stream(**kwargs):
        nonlocal provider_calls
        provider_calls += 1
        if provider_calls == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id="search-img-1",
                        function_name="web_search",
                        function_arguments=json.dumps({"query": "red panda"}),
                    )
                ]
            )
            yield StreamChunk(finish_reason="tool_calls")
        else:
            round_two_messages.extend(kwargs.get("messages") or [])
            yield StreamChunk(content="Here is a red panda [1].\n\n![Red panda](search-image:1)")
            yield StreamChunk(finish_reason="stop")
            yield StreamChunk(usage=UsageInfo(prompt_tokens=20, completion_tokens=10, cost=0.001))

    search_response = SearchResponse(
        [SearchResult(title="Red Panda", url="https://example.org/red-panda", snippet="Cute mammal.")],
        [
            ImageResult(
                img_src="https://img.example.org/panda-1.jpg",
                source_url="https://example.org/red-panda",
                title="Red Panda 1",
                thumbnail_src="https://img.example.org/panda-1-thumb.jpg",
            ),
            ImageResult(
                img_src="https://img.example.org/panda-2.jpg",
                source_url="https://example.org/red-panda-2",
                title="Red Panda 2",
            ),
        ],
    )
    save_session = _save_with_request_session()

    with (
        patch("quip.services.completion.stream.openrouter.stream_completion", new=mock_stream),
        patch("quip.services.search.web_search", new=AsyncMock(return_value=search_response)),
        patch("quip.services.messages_persist.async_session", new=save_session),
    ):
        response = await client.post(
            "/api/chat/completions",
            headers=auth_headers,
            json={
                "model": "google/gemini-2.0-flash-001",
                "message": "Show me a red panda",
            },
        )

    assert response.status_code == 200
    events = _parse_events(response.text)
    search_image_events = [payload for name, payload in events if name == "search_images"]
    assert search_image_events

    expected_images = [
        {
            "img_src": "https://img.example.org/panda-1.jpg",
            "thumbnail_src": "https://img.example.org/panda-1-thumb.jpg",
            "source_url": "https://example.org/red-panda",
            "title": "Red Panda 1",
        },
        {
            "img_src": "https://img.example.org/panda-2.jpg",
            "thumbnail_src": "",
            "source_url": "https://example.org/red-panda-2",
            "title": "Red Panda 2",
        },
    ]
    assert search_image_events[-1]["images"] == expected_images

    tool_msg = next(m for m in round_two_messages if m.get("role") == "tool")
    tool_payload = json.loads(tool_msg["content"])
    assert tool_payload["images"][0]["image_index"] == 1
    assert tool_payload["images"][0]["thumbnail_src"] == "https://img.example.org/panda-1-thumb.jpg"
    assert tool_payload["images"][1]["image_index"] == 2

    chat_id = next(payload["chat_id"] for name, payload in events if name == "chat")
    saved = await client.get(f"/api/chats/{chat_id}", headers=auth_headers)
    assert saved.status_code == 200
    assistant = next(m for m in saved.json()["messages"] if m["role"] == "assistant")
    assert assistant["search_images"] == expected_images


@pytest.mark.asyncio
async def test_proxy_image_disables_trust_env(client, auth_headers):
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    seen_trust_env: list[bool | None] = []
    real_client = httpx.AsyncClient

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Content-Type": "image/png"}, content=png_bytes)

    def factory(*args, **kwargs):
        seen_trust_env.append(kwargs.get("trust_env"))
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    with (
        patch("quip.services.url_security.socket.getaddrinfo", side_effect=_fake_public_dns),
        patch("quip.routers.proxy.httpx.AsyncClient", side_effect=factory),
    ):
        res = await client.get(
            "/api/proxy/image",
            params={"url": "https://cdn.example.test/trust-env.png"},
            headers=auth_headers,
        )

    assert res.status_code == 200
    assert seen_trust_env == [False]
