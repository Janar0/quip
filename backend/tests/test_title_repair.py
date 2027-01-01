"""Tests for resilient chat title parsing, JSON response_format fallback, and migration 0013."""

import asyncio
import json
import uuid
from unittest.mock import patch

import httpx
import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from quip.migrations.runner import SCHEMA_REVISION, _alembic_config, upgrade_schema
from quip.services import title as title_service


def test_parse_identity_handles_missing_emoji_key_and_flags():
    t1, e1 = title_service._parse_identity('{ "title": "Изучение китайских ключей", "🀄" }', "ключи")
    assert t1 == "Изучение китайских ключей"
    assert e1 == "🀄"

    t2, e2 = title_service._parse_identity('{ "title": "Изучение китайского языка", "🇨🇳" }', "китайский")
    assert t2 == "Изучение китайского языка"
    assert e2 == "🇨🇳"

    t3, e3 = title_service._parse_identity('{ "title": "Книги о синологе Леонтьеве", "📚" }', "книги")
    assert t3 == "Книги о синологе Леонтьеве"
    assert e3 == "📚"


def test_parse_identity_handles_prose_fences_escaped_quotes_and_never_leaks_json():
    raw = 'Sure! Here you go:\n```json\n{"title": "Статья \\"Мир\\"", "emoji": "✨"}\n```'
    t1, e1 = title_service._parse_identity(raw, "статья")
    assert t1 == 'Статья "Мир"'
    assert e1 == "✨"

    # Malformed JSON without a title field must fall back to user message, never raw JSON.
    t2, e2 = title_service._parse_identity('{"unexpected": 123}', "Погода в Москве сегодня")
    assert not t2.startswith("{")
    assert "Погода в Москве" in t2
    assert e2 == "🌤"


def test_repair_broken_json_title_only_touches_json_title_objects():
    repaired = title_service.repair_broken_json_title('{ "title": "Соотнесение деятелей и дорог", "🚂" }')
    assert repaired == ("Соотнесение деятелей и дорог", "🚂")

    # Normal code snippets or chat text containing braces must be ignored.
    assert title_service.repair_broken_json_title("fun foo() { return 1 }") is None
    assert title_service.repair_broken_json_title('{"auth": "secret", "http": {}}') is None
    assert title_service.repair_broken_json_title("Обычное название чата") is None


@pytest.mark.asyncio
async def test_generate_chat_identity_retries_without_response_format_on_400():
    calls: list[dict] = []

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            calls.append(dict(kwargs["json"]))
            req = httpx.Request("POST", url)
            if len(calls) == 1:
                return httpx.Response(400, json={"error": {"message": "response_format unsupported"}}, request=req)
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{ "title": "Ремонт заголовков", "🛠" }'}}]},
                request=req,
            )

    with patch.object(title_service.httpx, "AsyncClient", return_value=_FakeClient()):
        result = await title_service.generate_chat_identity("Почини заголовки", "openai/gpt-6-luna", "sk-test")

    assert result == ("Ремонт заголовков", "🛠")
    assert len(calls) == 2
    assert calls[0].get("response_format") == {"type": "json_object"}
    assert "response_format" not in calls[1]


def test_migration_0013_repairs_broken_json_titles_and_preserves_normal_chats(tmp_path, monkeypatch):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'titles-0013.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = _alembic_config(database_url)
    command.upgrade(config, "0012")

    user_id = uuid.uuid4().hex
    broken_id = uuid.uuid4().hex
    normal_id = uuid.uuid4().hex
    code_id = uuid.uuid4().hex

    async def seed():
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO users (id, email, username, name, role) "
                        "VALUES (:id, :email, :username, :name, :role)"
                    ),
                    {"id": user_id, "email": "t@quip.dev", "username": "tuser", "name": "T", "role": "user"},
                )
                await conn.execute(
                    text("INSERT INTO chats (id, user_id, title, meta) VALUES (:id, :uid, :title, :meta)"),
                    {
                        "id": broken_id,
                        "uid": user_id,
                        "title": '{ "title": "Изучение китайских ключей", "🀄" }',
                        "meta": json.dumps({"existing": True}),
                    },
                )
                await conn.execute(
                    text("INSERT INTO chats (id, user_id, title, meta) VALUES (:id, :uid, :title, :meta)"),
                    {"id": normal_id, "uid": user_id, "title": "Обычный чат", "meta": None},
                )
                await conn.execute(
                    text("INSERT INTO chats (id, user_id, title, meta) VALUES (:id, :uid, :title, :meta)"),
                    {"id": code_id, "uid": user_id, "title": '{"auth": "token"}', "meta": None},
                )
        finally:
            await engine.dispose()

    asyncio.run(seed())
    upgrade_schema(database_url)

    async def verify():
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as conn:
                rev = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
                assert rev == SCHEMA_REVISION == "0013"
                b_title, b_meta = (
                    await conn.execute(text("SELECT title, meta FROM chats WHERE id = :id"), {"id": broken_id})
                ).one()
                assert b_title == "Изучение китайских ключей"
                meta_obj = json.loads(b_meta) if isinstance(b_meta, str) else b_meta
                assert meta_obj["emoji"] == "🀄"
                assert meta_obj["existing"] is True

                n_title = (
                    await conn.execute(text("SELECT title FROM chats WHERE id = :id"), {"id": normal_id})
                ).scalar_one()
                assert n_title == "Обычный чат"

                c_title = (
                    await conn.execute(text("SELECT title FROM chats WHERE id = :id"), {"id": code_id})
                ).scalar_one()
                assert c_title == '{"auth": "token"}'
        finally:
            await engine.dispose()

    asyncio.run(verify())
