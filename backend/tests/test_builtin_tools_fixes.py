"""Regression tests for Task 6 built-in tools: weather, sports, image/music gen, and audio Range."""

import base64
import html
import json
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from quip.core.config import set_setting
from quip.models.chat import Chat
from quip.models.usage import UsageLog
from quip.models.user import User
from quip.routers import audio as audio_router
from quip.services import image_gen, music_gen, skill_store
from quip.services.tools import execute_tool_call
from quip.skills import HANDLERS
from quip.skills.tools import image_generation as image_gen_skill
from quip.skills.widgets import sports as sports_skill
from quip.skills.widgets import weather as weather_skill

_MUSTACHE_TAG_RE = re.compile(r"\{\{\{(.+?)\}\}\}|\{\{([#^/!&]?)(.+?)\}\}", re.DOTALL)


def _parse_mustache(template: str) -> list:
    frames: list[tuple[str | None, str | None, list]] = [(None, None, [])]
    pos = 0
    for match in _MUSTACHE_TAG_RE.finditer(template):
        if match.start() > pos:
            frames[-1][2].append(("text", template[pos : match.start()]))
        pos = match.end()
        if match.group(1) is not None:
            frames[-1][2].append(("raw", match.group(1).strip()))
            continue
        sigil = match.group(2)
        name = match.group(3).strip()
        if sigil == "!":
            continue
        if sigil == "&":
            frames[-1][2].append(("raw", name))
        elif sigil == "":
            frames[-1][2].append(("var", name))
        elif sigil in ("#", "^"):
            frames.append((sigil, name, []))
        elif sigil == "/":
            if len(frames) == 1 or frames[-1][1] != name:
                raise ValueError(f"Unmatched Mustache closing tag: {{{{/{name}}}}}")
            open_sigil, open_name, children = frames.pop()
            frames[-1][2].append((open_sigil, open_name, children))
    if pos < len(template):
        frames[-1][2].append(("text", template[pos:]))
    if len(frames) != 1:
        raise ValueError(f"Unclosed Mustache section: {{{{#{frames[-1][1]}}}}}")
    return frames[0][2]


def _lookup_mustache(name: str, stack: list):
    if name == ".":
        return stack[-1]
    parts = name.split(".")
    first = parts[0]
    for ctx in reversed(stack):
        if isinstance(ctx, dict) and first in ctx:
            val = ctx[first]
            for part in parts[1:]:
                if isinstance(val, dict) and part in val:
                    val = val[part]
                else:
                    return None
            return val
    return None


def _render_mustache_nodes(nodes: list, stack: list) -> str:
    out: list[str] = []
    for node in nodes:
        kind = node[0]
        if kind == "text":
            out.append(node[1])
        elif kind in ("var", "raw"):
            val = _lookup_mustache(node[1], stack)
            if val is not None:
                text = str(val)
                out.append(html.escape(text, quote=True) if kind == "var" else text)
        elif kind == "#":
            _, name, children = node
            val = _lookup_mustache(name, stack)
            if isinstance(val, list):
                for item in val:
                    out.append(_render_mustache_nodes(children, [*stack, item]))
            elif isinstance(val, dict) or bool(val):
                out.append(_render_mustache_nodes(children, [*stack, val]))
        elif kind == "^":
            _, name, children = node
            val = _lookup_mustache(name, stack)
            is_falsy = (isinstance(val, list) and len(val) == 0) or (not isinstance(val, (list, dict)) and not val)
            if is_falsy:
                out.append(_render_mustache_nodes(children, stack))
    return "".join(out)


def _render_mustache(template: str, data: dict) -> str:
    """Render Mustache templates without depending on frontend/node_modules in backend CI."""
    return _render_mustache_nodes(_parse_mustache(template), [data])


def _fake_skill(
    skill_id: str,
    *,
    category: str = "tool",
    skill_type: str = "content",
    enabled: bool = True,
    settings: dict | None = None,
    settings_schema: list | None = None,
):
    return SimpleNamespace(
        id=skill_id,
        name=skill_id,
        description=f"Skill {skill_id}",
        category=category,
        type=skill_type,
        enabled=enabled,
        is_internal=False,
        is_builtin=True,
        prompt_instructions="instructions",
        data_schema=None,
        settings=settings or {},
        settings_schema=settings_schema or [],
    )


async def _create_user_and_chat(db_session):
    user = User(
        id=uuid4(),
        email=f"u-{uuid4().hex[:8]}@quip.dev",
        username=f"u-{uuid4().hex[:8]}",
        name="Media Tester",
        role="user",
    )
    db_session.add(user)
    await db_session.flush()
    chat = Chat(id=uuid4(), user_id=user.id, title="Media Test Chat")
    db_session.add(chat)
    await db_session.commit()
    return user, chat


class _FakeAsyncClient:
    def __init__(self, *, get_handler=None, post_handler=None, stream_handler=None):
        self._get_handler = get_handler
        self._post_handler = post_handler
        self._stream_handler = stream_handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url, **kwargs):
        return await self._get_handler(url, **kwargs)

    async def post(self, url, **kwargs):
        return await self._post_handler(url, **kwargs)

    def stream(self, method, url, **kwargs):
        return self._stream_handler(method, url, **kwargs)


class _FakeStreamResponse:
    def __init__(self, status_code: int, lines: list[str], body: bytes = b""):
        self.status_code = status_code
        self._lines = lines
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def aread(self):
        return self._body

    async def aiter_lines(self):
        for line in self._lines:
            yield line


def _make_response(status_code: int, payload: dict) -> httpx.Response:
    req = httpx.Request("POST", "https://example.test")
    return httpx.Response(status_code, json=payload, request=req)


@pytest.mark.asyncio
async def test_weather_unwraps_params_allows_zero_coords_and_uses_open_meteo_by_default(monkeypatch):
    monkeypatch.setitem(HANDLERS, "weather", weather_skill._handler)
    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "weather": _fake_skill(
                "weather",
                category="widget",
                skill_type="api",
                settings={"gismeteo_api_key": ""},
                settings_schema=weather_skill.SKILL["settings_schema"],
            )
        },
    )
    captured: dict = {}

    async def fake_get(url, **kwargs):
        captured["url"] = url
        captured["params"] = kwargs.get("params", {})
        return _make_response(
            200,
            {
                "current": {
                    "temperature_2m": 26.4,
                    "apparent_temperature": 28.1,
                    "relative_humidity_2m": 80,
                    "wind_speed_10m": 4.2,
                    "wind_direction_10m": 90,
                    "surface_pressure": 1013.25,
                    "weather_code": 2,
                },
                "daily": {
                    "time": [
                        "2027-01-01",
                        "2027-01-02",
                        "2027-01-03",
                        "2027-01-04",
                        "2027-01-05",
                    ],
                    "temperature_2m_max": [27.0, 28.0, 27.5, 26.8, 27.2],
                    "temperature_2m_min": [24.0, 24.5, 23.9, 23.5, 24.1],
                    "weather_code": [0, 1, 2, 61, 95],
                },
            },
        )

    with patch.object(
        weather_skill.httpx,
        "AsyncClient",
        side_effect=lambda *a, **kw: _FakeAsyncClient(get_handler=fake_get),
    ):
        raw = await execute_tool_call(
            AsyncMock(),
            None,
            str(uuid4()),
            "use_widget",
            json.dumps({"name": "weather", "params": {"lat": 0, "lon": 0, "city": "Null Island"}}),
        )

    parsed = json.loads(raw)
    assert parsed["widget"] is True
    assert parsed["template"] == "weather"
    assert captured["url"].startswith("https://api.open-meteo.com/v1/forecast")
    assert captured["params"]["latitude"] == 0
    assert captured["params"]["longitude"] == 0
    data = parsed["data"]
    assert data["city"] == "Null Island"
    assert data["temp"] == 26
    assert data["wind_dir"] == "E"
    assert data["pressure"] == round(1013.25 * 0.75006)
    assert len(data["forecast"]) == 5

    rendered = _render_mustache(weather_skill.SKILL["template_html"], data)
    assert rendered.count('class="ww-day"') == 5


@pytest.mark.asyncio
async def test_weather_uses_gismeteo_when_api_key_configured(monkeypatch):
    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "weather": _fake_skill(
                "weather",
                category="widget",
                skill_type="api",
                settings={"gismeteo_api_key": "gis-secret"},
                settings_schema=weather_skill.SKILL["settings_schema"],
            )
        },
    )
    urls: list[str] = []

    async def fake_get(url, **kwargs):
        urls.append(url)
        assert kwargs["headers"]["X-Gismeteo-Token"] == "gis-secret"
        if "current" in url:
            return _make_response(
                200,
                {
                    "data": {
                        "city": {"name": "Equator Buoy"},
                        "temperature": {"air": {"C": 25.0}, "comfort": {"C": 26.0}},
                        "humidity": {"percent": 75},
                        "wind": {"speed": {"m_s": 3.0}, "direction": {"scale_8": "N"}},
                        "pressure": {"mm_hg_atm": 760},
                        "description": {"full": "Clear"},
                        "icon": {"emoji": "☀️"},
                    }
                },
            )
        return _make_response(200, {"data": []})

    with patch.object(
        weather_skill.httpx,
        "AsyncClient",
        side_effect=lambda *a, **kw: _FakeAsyncClient(get_handler=fake_get),
    ):
        data = await weather_skill._handler({"params": {"lat": 0.0, "lon": 0.0, "city": "Fallback"}})

    assert len(urls) == 2
    assert all(u.startswith("https://api.gismeteo.net/") for u in urls)
    assert data["city"] == "Equator Buoy"


@pytest.mark.asyncio
async def test_widget_handler_error_returns_tool_error_not_empty_widget(monkeypatch):
    monkeypatch.setitem(HANDLERS, "weather", weather_skill._handler)
    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "weather": _fake_skill(
                "weather",
                category="widget",
                skill_type="api",
                settings={"gismeteo_api_key": ""},
                settings_schema=weather_skill.SKILL["settings_schema"],
            )
        },
    )
    raw = await execute_tool_call(
        AsyncMock(),
        None,
        str(uuid4()),
        "use_widget",
        json.dumps({"name": "weather", "params": {}}),
    )
    parsed = json.loads(raw)
    assert "lat and lon are required" in parsed.get("error", "")
    assert "widget" not in parsed


@pytest.mark.asyncio
async def test_weather_geocodes_city_name_automatically_when_coords_omitted(monkeypatch):
    monkeypatch.setitem(HANDLERS, "weather", weather_skill._handler)
    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "weather": _fake_skill(
                "weather",
                category="widget",
                skill_type="api",
                settings={"gismeteo_api_key": ""},
                settings_schema=weather_skill.SKILL["settings_schema"],
            )
        },
    )
    urls: list[str] = []

    async def fake_get(url, **kwargs):
        urls.append(url)
        if "geocoding-api.open-meteo.com" in url:
            assert kwargs["params"]["language"] == "ru"
            return _make_response(
                200,
                {"results": [{"name": "Москва", "latitude": 55.7558, "longitude": 37.6173}]},
            )
        return _make_response(
            200,
            {
                "current": {
                    "temperature_2m": -1.2,
                    "apparent_temperature": -5.4,
                    "relative_humidity_2m": 85,
                    "wind_speed_10m": 4.2,
                    "wind_direction_10m": 135,
                    "surface_pressure": 997.2,
                    "weather_code": 3,
                },
                "daily": {
                    "time": ["2027-01-01"],
                    "temperature_2m_max": [2.0],
                    "temperature_2m_min": [0.0],
                    "weather_code": [3],
                },
            },
        )

    with patch.object(
        weather_skill.httpx,
        "AsyncClient",
        side_effect=lambda *a, **kw: _FakeAsyncClient(get_handler=fake_get),
    ):
        raw = await execute_tool_call(
            AsyncMock(),
            None,
            str(uuid4()),
            "use_widget",
            json.dumps({"name": "weather", "params": {"city": "Москва"}}),
        )

    parsed = json.loads(raw)
    assert parsed["widget"] is True
    assert parsed["data"]["city"] == "Москва"
    assert parsed["data"]["temp"] == -1
    assert any("geocoding-api.open-meteo.com" in u for u in urls)


@pytest.mark.asyncio
async def test_sports_mustache_renders_single_table_and_event_list(monkeypatch):
    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "sports": _fake_skill(
                "sports",
                category="widget",
                skill_type="content",
            )
        },
    )
    payload = {
        "type": "match",
        "league": "Premier League",
        "status": "FT",
        "home": {"name": "Arsenal", "score": 2, "logo_letter": "A"},
        "away": {"name": "Chelsea", "score": 1, "logo_letter": "C"},
        "events": ["23' Saka", "81' Palmer"],
        "teams": [
            {"pos": 1, "name": "Arsenal", "played": 30, "won": 22, "drawn": 5, "lost": 3, "gd": "+42", "points": 71},
            {"pos": 2, "name": "Liverpool", "played": 30, "won": 20, "drawn": 7, "lost": 3, "gd": "+38", "points": 67},
            {"pos": 3, "name": "Chelsea", "played": 30, "won": 18, "drawn": 6, "lost": 6, "gd": "+20", "points": 60},
        ],
    }

    assert "handler" in sports_skill.SKILL
    monkeypatch.setitem(HANDLERS, "sports", sports_skill.SKILL["handler"])
    raw = await execute_tool_call(
        AsyncMock(),
        None,
        str(uuid4()),
        "use_widget",
        json.dumps({"name": "sports", "data": payload}),
    )
    parsed = json.loads(raw)
    assert parsed["widget"] is True
    data = parsed["data"]

    rendered = _render_mustache(sports_skill.SKILL["template_html"], data)
    assert rendered.count("<table") == 1
    assert rendered.count('class="ws-t-name"') == 3
    assert rendered.count('class="ws-events"') == 1
    assert rendered.count('class="ws-event"') == 2


@pytest.mark.asyncio
async def test_image_gen_retries_without_image_config_on_400_and_records_usage_log(monkeypatch, db_session, tmp_path):
    assert image_gen_skill.SKILL["default_settings"]["model"] == "google/gemini-2.5-flash-image-preview"
    assert image_gen_skill.SKILL["settings_schema"][0]["default"] == "google/gemini-2.5-flash-image-preview"

    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "image_generation": _fake_skill(
                "image_generation",
                settings={"model": "google/gemini-2.5-flash-image-preview"},
                settings_schema=image_gen_skill.SKILL["settings_schema"],
            )
        },
    )
    monkeypatch.setattr(image_gen, "GENERATED_DIR", tmp_path)
    set_setting("openrouter_api_key", "test-openrouter-key")

    user, chat = await _create_user_and_chat(db_session)
    calls: list[dict] = []
    png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode("ascii")

    async def fake_post(url, **kwargs):
        body = dict(kwargs["json"])
        calls.append(body)
        if len(calls) == 1:
            return _make_response(400, {"error": {"message": "image_config is not supported"}})
        return _make_response(
            200,
            {
                "model": "google/gemini-2.5-flash-image-preview",
                "choices": [
                    {
                        "message": {
                            "content": "Here is your image",
                            "images": [{"image_url": {"url": f"data:image/png;base64,{png_b64}"}}],
                        }
                    }
                ],
                "usage": {"cost": 0.039},
            },
        )

    with patch.object(
        image_gen.httpx,
        "AsyncClient",
        side_effect=lambda *a, **kw: _FakeAsyncClient(post_handler=fake_post),
    ):
        raw = await execute_tool_call(
            AsyncMock(),
            None,
            str(chat.id),
            "generate_image",
            json.dumps({"prompt": "A red apple", "aspect_ratio": "16:9", "image_size": "2K"}),
            db=db_session,
            user_id=user.id,
        )

    parsed = json.loads(raw)
    assert parsed["generated_image"] is True
    assert parsed["model"] == "google/gemini-2.5-flash-image-preview"
    assert len(calls) == 2
    assert "image_config" in calls[0]
    assert "image_config" not in calls[1]

    logs = (await db_session.execute(select(UsageLog).where(UsageLog.user_id == user.id))).scalars().all()
    assert len(logs) == 1
    assert logs[0].chat_id == chat.id
    assert logs[0].model == "google/gemini-2.5-flash-image-preview"
    assert float(logs[0].cost) == pytest.approx(0.039)


@pytest.mark.asyncio
async def test_music_gen_decodes_padded_chunks_reads_empty_choices_usage_and_raises_sse_error(
    monkeypatch, db_session, tmp_path
):
    monkeypatch.setattr(
        skill_store,
        "_skills_cache",
        {
            "music_generation": _fake_skill(
                "music_generation",
                settings={"model": music_gen.MUSIC_MODEL_DEFAULT},
            )
        },
    )
    monkeypatch.setattr(music_gen, "GENERATED_DIR", tmp_path)
    set_setting("openrouter_api_key", "test-openrouter-key")

    user, chat = await _create_user_and_chat(db_session)
    original_bytes = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00data\x01\x02\x03\x04\x05"
    # Independently base64-encode slices producing '=' and '==' padding mid-stream.
    parts = [original_bytes[:1], original_bytes[1:6], original_bytes[6:13], original_bytes[13:]]
    b64_parts = [base64.b64encode(p).decode("ascii") for p in parts]
    assert any(p.endswith("==") for p in b64_parts)
    assert any(p.endswith("=") and not p.endswith("==") for p in b64_parts)

    sse_lines = [
        f"data: {json.dumps({'choices': [{'delta': {'audio': {'data': p, 'transcript': '♪' if i == 0 else ''}}}]})}"
        for i, p in enumerate(b64_parts)
    ]
    sse_lines.append(f"data: {json.dumps({'choices': [], 'usage': {'cost': 0.05}})}")
    sse_lines.append("data: [DONE]")

    with patch.object(
        music_gen.httpx,
        "AsyncClient",
        side_effect=lambda *a, **kw: _FakeAsyncClient(
            stream_handler=lambda m, u, **kw: _FakeStreamResponse(200, sse_lines)
        ),
    ):
        raw = await execute_tool_call(
            AsyncMock(),
            None,
            str(chat.id),
            "generate_music",
            json.dumps({"prompt": "calm piano"}),
            db=db_session,
            user_id=user.id,
        )

    parsed = json.loads(raw)
    assert parsed["generated_music"] is True
    assert parsed["cost"] == pytest.approx(0.05)
    filename = parsed["url"].removeprefix("/api/audio/")
    assert (tmp_path / filename).read_bytes() == original_bytes

    logs = (await db_session.execute(select(UsageLog).where(UsageLog.user_id == user.id))).scalars().all()
    assert len(logs) == 1
    assert logs[0].chat_id == chat.id
    assert logs[0].model == music_gen.MUSIC_MODEL_DEFAULT
    assert float(logs[0].cost) == pytest.approx(0.05)

    error_lines = [
        f"data: {json.dumps({'error': {'message': 'Rate limit exceeded'}})}",
        "data: [DONE]",
    ]
    with patch.object(
        music_gen.httpx,
        "AsyncClient",
        side_effect=lambda *a, **kw: _FakeAsyncClient(
            stream_handler=lambda m, u, **kw: _FakeStreamResponse(200, error_lines)
        ),
    ):
        with pytest.raises(ValueError, match="Rate limit exceeded"):
            await music_gen.generate_music("calm piano", api_key="test-openrouter-key")


@pytest.mark.asyncio
async def test_audio_endpoint_supports_http_range(client, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_router, "GENERATED_DIR", tmp_path)
    sample = b"0123456789abcdefghijklmnopqrstuvwxyz"
    (tmp_path / "test-clip.wav").write_bytes(sample)

    res = await client.get("/api/audio/test-clip.wav", headers={"Range": "bytes=0-15"})
    assert res.status_code == 206
    assert res.content == sample[:16]
    assert res.headers["content-range"] == f"bytes 0-15/{len(sample)}"
    assert res.headers["accept-ranges"] == "bytes"
    assert res.headers["content-type"].startswith("audio/wav")
