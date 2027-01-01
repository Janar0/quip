"""End-to-end mocked coverage for deterministic search sources, live streaming, and budgets."""

import asyncio
import json
import socket
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from quip.core.config import set_setting
from quip.providers.openrouter import StreamChunk, ToolCallDelta, UsageInfo
from quip.services import skill_store
from quip.services.search import SearchResponse, SearchResult


@pytest.fixture(autouse=True)
def _enable_web_search_skill(monkeypatch):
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


def _configure_search_completion():
    set_setting("openrouter_api_key", "test-key")
    set_setting("search_enabled", "true")
    set_setting("search_provider", "tavily")
    set_setting("rag_enabled", "false")
    set_setting("artifacts_enabled", "false")
    set_setting("sandbox_enabled", "false")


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


def _event_payloads(body: str, event_name: str) -> list[dict]:
    return [payload for name, payload in _parse_events(body) if name == event_name]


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


@pytest.mark.asyncio
async def test_search_mode_streams_live_assigns_citation_ids_and_persists_structured_sources(client, auth_headers):
    _configure_search_completion()
    requested_tools = [("web_search", {"query": f"search angle {n}"}) for n in range(1, 7)] + [
        ("read_url", {"url": "https://example.test/page-1"}),
        ("read_url", {"url": "https://example.com/source"}),
        ("read_url", {"url": "https://example.test/page-3"}),
    ]
    malicious_source_title = "[click](https://evil.example) <img src=x onerror=alert(1)> \\ **bold**"
    part_1 = "Part 1 [1]. "
    part_2 = (
        "Part 2 [3].\n\n"
        "```md\n## Sources\n[1] Code - https://code.example.test\n```\n\n"
        "## Sources\n[1] Fake - https://evil.example.test/fake\n\n"
        "Trailing prose."
    )
    provider_calls = 0
    provider_tools = []
    provider_tool_choices = []
    round_two_messages = []

    async def mock_stream(**kwargs):
        nonlocal provider_calls
        provider_calls += 1
        provider_tools.append(kwargs.get("tools") or [])
        provider_tool_choices.append(kwargs.get("tool_choice"))
        if provider_calls == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=index,
                        id=f"tool-{index}",
                        function_name=name,
                        function_arguments=json.dumps(arguments),
                    )
                    for index, (name, arguments) in enumerate(requested_tools)
                ]
            )
            yield StreamChunk(finish_reason="tool_calls")
        else:
            round_two_messages.extend(kwargs.get("messages") or [])
            yield StreamChunk(content=part_1)
            await asyncio.sleep(0.05)
            yield StreamChunk(content=part_2)
            yield StreamChunk(finish_reason="stop")
            yield StreamChunk(usage=UsageInfo(prompt_tokens=50, completion_tokens=10, cost=0.001))

    search_response = SearchResponse(
        [
            SearchResult(
                title=malicious_source_title,
                url="https://Example.com/source#section",
                snippet="Retrieved evidence",
            ),
            SearchResult(
                title="Duplicate page",
                url="https://example.com:443/source",
                snippet="Duplicate retrieval",
            ),
            SearchResult(
                title="Unsafe protocol",
                url="javascript:alert(1)",
                snippet="Must not become a source",
            ),
            SearchResult(
                title="Malformed URL",
                url="https:///missing-host",
                snippet="Must not become a source",
            ),
            SearchResult(
                title="",
                url="https://second.example.test/docs",
                snippet="Second retrieved source",
            ),
        ],
        [],
        warning="Image lookup was unavailable.",
    )
    from quip.services.scraper import ReadUrlResult

    mock_search = AsyncMock(return_value=search_response)
    mock_page_read = AsyncMock(
        side_effect=lambda url, max_chars=15000: ReadUrlResult(
            url=url,
            title="",
            content="Page text",
            source="direct_html",
        )
    )
    save_session = _save_with_request_session()

    with (
        patch(
            "quip.services.url_security.socket.getaddrinfo",
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
        ),
        patch(
            "quip.services.completion.stream.openrouter.stream_completion",
            new=mock_stream,
        ),
        patch("quip.services.search.web_search", new=mock_search),
        patch("quip.services.scraper.read_url_with_meta", new=mock_page_read),
        patch("quip.services.messages_persist.async_session", new=save_session),
    ):
        response = await client.post(
            "/api/chat/completions",
            headers=auth_headers,
            json={
                "model": "google/gemini-2.0-flash-001",
                "message": "Search current sources",
                "mode_hint": "search",
            },
        )

    assert response.status_code == 200
    assert provider_calls == 2
    assert provider_tools[1]
    assert provider_tool_choices[1] == "none"
    assert mock_search.await_count == 5
    assert mock_page_read.await_count == 2

    all_events = _parse_events(response.text)
    event_names = [name for name, _ in all_events]
    done_idx = event_names.index("done")
    content_indices = [idx for idx, name in enumerate(event_names) if name == "content"]
    assert len(content_indices) >= 2
    assert all(idx < done_idx for idx in content_indices)

    # Check tool JSON sent back to the LLM carries deterministic citation IDs.
    llm_tool_msgs = [m for m in round_two_messages if m.get("role") == "tool"]
    first_search_payload = json.loads(llm_tool_msgs[0]["content"])
    assert first_search_payload["results"][0]["citation_id"] == 1
    assert first_search_payload["results"][1]["citation_id"] == 1
    assert "citation_id" not in first_search_payload["results"][2]
    assert "citation_id" not in first_search_payload["results"][3]
    assert first_search_payload["results"][4]["citation_id"] == 2

    read_url_payload_1 = json.loads(llm_tool_msgs[6]["content"])
    assert read_url_payload_1["citation_id"] == 3
    read_url_payload_dup = json.loads(llm_tool_msgs[7]["content"])
    assert read_url_payload_dup["citation_id"] == 1

    # Check out-of-band sources SSE event.
    sources_events = _event_payloads(response.text, "sources")
    assert sources_events
    final_sources = sources_events[-1]["sources"]
    assert len(final_sources) == 3
    assert [s["num"] for s in final_sources] == [1, 2, 3]
    assert final_sources[0] == {
        "num": 1,
        "title": malicious_source_title,
        "url": "https://Example.com/source#section",
        "domain": "example.com",
    }
    assert final_sources[1] == {
        "num": 2,
        "title": "second.example.test",
        "url": "https://second.example.test/docs",
        "domain": "second.example.test",
    }
    assert final_sources[2] == {
        "num": 3,
        "title": "example.test",
        "url": "https://example.test/page-1",
        "domain": "example.test",
    }
    assert all("javascript:" not in s["url"] for s in final_sources)

    # Check content_replace emits cleaned prose without quip-source-v1: or fake Sources block.
    replace_events = _event_payloads(response.text, "content_replace")
    assert len(replace_events) == 1
    cleaned = replace_events[0]["text"]
    assert "Part 1 [1]." in cleaned
    assert "Part 2 [3]." in cleaned
    assert "```md\n## Sources\n[1] Code - https://code.example.test\n```" in cleaned
    assert "https://evil.example.test/fake" not in cleaned
    assert "Trailing prose." in cleaned
    assert "quip-source-v1:" not in cleaned

    replace_idx = event_names.index("content_replace")
    assert replace_idx < done_idx

    tool_events = _event_payloads(response.text, "tool_result")
    assert len(tool_events) == 9
    assert sum(event["status"] == "completed" for event in tool_events) == 7
    assert sum(event["status"] == "error" for event in tool_events) == 2

    chat_id = _event_payloads(response.text, "chat")[0]["chat_id"]
    saved = await client.get(f"/api/chats/{chat_id}", headers=auth_headers)
    assert saved.status_code == 200
    assistant = next(message for message in saved.json()["messages"] if message["role"] == "assistant")
    assert assistant["content"] == cleaned
    assert assistant["sources"] == final_sources
    assert "quip-source-v1:" not in assistant["content"]
    assert "https://evil.example.test/fake" not in assistant["content"]
    assert "Trailing prose." in assistant["content"]
    assert len(assistant["tool_calls"]) == 9
    search_calls = [call for call in assistant["tool_calls"] if call["name"] == "web_search"]
    read_calls = [call for call in assistant["tool_calls"] if call["name"] == "read_url"]
    assert sum(call["status"] == "completed" for call in search_calls) == 5
    assert sum(call["status"] == "completed" for call in read_calls) == 2
    assert sum(call["status"] == "error" for call in search_calls) == 1
    assert sum(call["status"] == "error" for call in read_calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("search_response", "tool_status"),
    [
        (SearchResponse([], [], error="Tavily search is unavailable."), "error"),
        (SearchResponse([], []), "completed"),
    ],
    ids=["error", "no-results"],
)
async def test_search_error_removes_model_authored_sources_when_no_real_sources_exist(
    client, auth_headers, search_response, tool_status
):
    _configure_search_completion()
    provider_calls = 0
    answer = (
        "Search was unavailable, so I could not verify current information.\n\n"
        "**Sources:**\n[1] Invented page - https://evil.example.test/fake\n\n"
        "This ordinary explanation must remain. Keep this link: https://support.example.test/guide."
    )

    async def mock_stream(**kwargs):
        nonlocal provider_calls
        provider_calls += 1
        if provider_calls == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id="failed-search",
                        function_name="web_search",
                        function_arguments=json.dumps({"query": "current information"}),
                    )
                ]
            )
            yield StreamChunk(finish_reason="tool_calls")
        else:
            yield StreamChunk(content=answer)
            yield StreamChunk(finish_reason="stop")
            yield StreamChunk(usage=UsageInfo(prompt_tokens=30, completion_tokens=10, cost=0.001))

    mock_search = AsyncMock(return_value=search_response)
    save_session = _save_with_request_session()

    with (
        patch(
            "quip.services.completion.stream.openrouter.stream_completion",
            new=mock_stream,
        ),
        patch("quip.services.search.web_search", new=mock_search),
        patch("quip.services.messages_persist.async_session", new=save_session),
    ):
        response = await client.post(
            "/api/chat/completions",
            headers=auth_headers,
            json={
                "model": "google/gemini-2.0-flash-001",
                "message": "Find a current source",
                "mode_hint": "search",
            },
        )

    assert response.status_code == 200
    assert _event_payloads(response.text, "sources") == []
    replace_events = _event_payloads(response.text, "content_replace")
    assert len(replace_events) == 1
    cleaned = replace_events[0]["text"]
    assert "Search was unavailable" in cleaned
    assert "Sources" not in cleaned
    assert "https://evil.example.test/fake" not in cleaned
    assert "This ordinary explanation must remain." in cleaned
    assert "https://support.example.test/guide" in cleaned

    chat_id = _event_payloads(response.text, "chat")[0]["chat_id"]
    saved = await client.get(f"/api/chats/{chat_id}", headers=auth_headers)
    assistant = next(message for message in saved.json()["messages"] if message["role"] == "assistant")
    assert assistant["content"] == cleaned
    assert not assistant.get("sources")
    assert "Sources" not in assistant["content"]
    assert assistant["tool_calls"][0]["status"] == tool_status
    expected_result_status = "error" if search_response.error else "no_results"
    assert assistant["tool_calls"][0]["result"]["status"] == expected_result_status


@pytest.mark.asyncio
async def test_ordinary_chat_keeps_its_authored_sources_content_unchanged(client, auth_headers):
    _configure_search_completion()
    answer = (
        "Regular answer with https://docs.example.test/reference.\n\n"
        "---\n**Sources:**\n"
        "[1] User-provided reference - https://docs.example.test/reference"
    )

    async def mock_stream(**kwargs):
        yield StreamChunk(content=answer)
        yield StreamChunk(finish_reason="stop")
        yield StreamChunk(usage=UsageInfo(prompt_tokens=20, completion_tokens=8, cost=0.001))

    with patch(
        "quip.services.completion.stream.openrouter.stream_completion",
        new=mock_stream,
    ):
        response = await client.post(
            "/api/chat/completions",
            headers=auth_headers,
            json={
                "model": "google/gemini-2.0-flash-001",
                "message": "Summarize my reference",
            },
        )

    assert response.status_code == 200
    assert _event_payloads(response.text, "content_replace") == []
    assert _event_payloads(response.text, "sources") == []
    streamed_answer = "".join(event["text"] for event in _event_payloads(response.text, "content"))
    assert streamed_answer == answer


@pytest.mark.asyncio
async def test_normal_chat_with_web_search_assigns_citation_ids_and_persists_sources(client, auth_headers):
    _configure_search_completion()
    provider_calls = 0
    round_two_messages = []

    async def mock_stream(**kwargs):
        nonlocal provider_calls
        provider_calls += 1
        if provider_calls == 1:
            yield StreamChunk(
                tool_calls=[
                    ToolCallDelta(
                        index=0,
                        id="normal-search-1",
                        function_name="web_search",
                        function_arguments=json.dumps({"query": "latest release"}),
                    )
                ]
            )
            yield StreamChunk(finish_reason="tool_calls")
        else:
            round_two_messages.extend(kwargs.get("messages") or [])
            yield StreamChunk(content="Latest release is 2.0 [1].\n\n**Sources:**\n[1] Old - https://evil.test/fake")
            yield StreamChunk(finish_reason="stop")
            yield StreamChunk(usage=UsageInfo(prompt_tokens=20, completion_tokens=8, cost=0.001))

    search_response = SearchResponse(
        [
            SearchResult(
                title="Release Notes",
                url="https://www.example.org/releases/2.0",
                snippet="Version 2.0 released.",
            ),
            SearchResult(
                title="Localhost blocked",
                url="http://localhost:8080/internal",
                snippet="Should be dropped.",
            ),
            SearchResult(
                title="Private IP blocked",
                url="http://192.168.1.10/admin",
                snippet="Should be dropped.",
            ),
        ],
        [],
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
                "message": "What is the latest release?",
            },
        )

    assert response.status_code == 200
    tool_msg = next(m for m in round_two_messages if m.get("role") == "tool")
    tool_payload = json.loads(tool_msg["content"])
    assert tool_payload["results"][0]["citation_id"] == 1
    assert "citation_id" not in tool_payload["results"][1]
    assert "citation_id" not in tool_payload["results"][2]

    sources_events = _event_payloads(response.text, "sources")
    assert len(sources_events) == 1
    expected_sources = [
        {
            "num": 1,
            "title": "Release Notes",
            "url": "https://www.example.org/releases/2.0",
            "domain": "example.org",
        }
    ]
    assert sources_events[0]["sources"] == expected_sources

    replace_events = _event_payloads(response.text, "content_replace")
    assert len(replace_events) == 1
    assert replace_events[0]["text"] == "Latest release is 2.0 [1]."

    chat_id = _event_payloads(response.text, "chat")[0]["chat_id"]
    saved = await client.get(f"/api/chats/{chat_id}", headers=auth_headers)
    assistant = next(message for message in saved.json()["messages"] if message["role"] == "assistant")
    assert assistant["sources"] == expected_sources
    assert assistant["content"] == "Latest release is 2.0 [1]."
    assert "quip-source-v1:" not in assistant["content"]
