import asyncio
import json
import uuid

from alembic import command
from sqlalchemy import event, inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from quip.migrations.runner import SCHEMA_REVISION, _alembic_config, upgrade_schema


async def _schema_snapshot(database_url: str):
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            tables, chat_columns, file_columns, token_columns, tool_columns = await connection.run_sync(
                lambda sync_connection: (
                    (tables := set(inspect(sync_connection).get_table_names())),
                    {column["name"] for column in inspect(sync_connection).get_columns("chats")},
                    {column["name"] for column in inspect(sync_connection).get_columns("files")},
                    {column["name"] for column in inspect(sync_connection).get_columns("telegram_link_tokens")},
                    (
                        {column["name"] for column in inspect(sync_connection).get_columns("voice_tool_calls")}
                        if "voice_tool_calls" in tables
                        else set()
                    ),
                )
            )
            revision = (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
            return tables, chat_columns, file_columns, token_columns, tool_columns, revision
    finally:
        await engine.dispose()


def test_fresh_database_migrates_to_workspace_head(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'migrations.db'}"

    upgrade_schema(database_url)
    # A second boot must be an idempotent no-op.
    upgrade_schema(database_url)

    tables, chat_columns, file_columns, token_columns, tool_columns, revision = asyncio.run(
        _schema_snapshot(database_url)
    )
    assert {
        "workspaces",
        "workspace_members",
        "chat_runs",
        "telegram_link_tokens",
        "telegram_updates",
        "voice_calls",
        "voice_tool_calls",
    }.issubset(tables)
    assert "workspace_id" in chat_columns
    assert "workspace_id" in file_columns
    assert {"user_id", "telegram_user_id"}.issubset(token_columns)
    assert "execution_started" in tool_columns
    assert revision == SCHEMA_REVISION == "0012"


def test_voice_migration_can_downgrade_and_upgrade(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'voice-migrations.db'}"
    config = _alembic_config(database_url)

    upgrade_schema(database_url)
    command.downgrade(config, "0007")
    tables, *_rest, revision = asyncio.run(_schema_snapshot(database_url))
    assert "voice_calls" not in tables
    assert "voice_tool_calls" not in tables
    assert revision == "0007"

    command.upgrade(config, "head")
    tables, *_rest, revision = asyncio.run(_schema_snapshot(database_url))
    assert {"voice_calls", "voice_tool_calls"}.issubset(tables)
    assert revision == SCHEMA_REVISION == "0012"
    tool_columns = _rest[-1]
    assert "execution_started" in tool_columns


async def _seed_unversioned_baseline(database_url: str):
    engine = create_async_engine(database_url)
    user_id = uuid.uuid4()
    chat_id = uuid.uuid4()
    file_id = uuid.uuid4()
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO users (id, email, username, name, role) VALUES (:id, :email, :username, :name, :role)"
                ),
                {
                    "id": user_id.hex,
                    "email": "legacy@quip.dev",
                    "username": "legacy",
                    "name": "Legacy User",
                    "role": "admin",
                },
            )
            await connection.execute(
                text("INSERT INTO chats (id, user_id, title) VALUES (:id, :user_id, :title)"),
                {"id": chat_id.hex, "user_id": user_id.hex, "title": "Legacy chat"},
            )
            await connection.execute(
                text(
                    "INSERT INTO files (id, user_id, filename, storage_path) "
                    "VALUES (:id, :user_id, :filename, :storage_path)"
                ),
                {
                    "id": file_id.hex,
                    "user_id": user_id.hex,
                    "filename": "legacy.txt",
                    "storage_path": "legacy/file.txt",
                },
            )
            await connection.execute(text("DROP TABLE alembic_version"))
    finally:
        await engine.dispose()


def test_unversioned_database_is_stamped_and_backfilled(tmp_path, monkeypatch):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(_alembic_config(database_url), "0001")
    asyncio.run(_seed_unversioned_baseline(database_url))

    upgrade_schema(database_url)

    async def verify():
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                workspace_count = (await connection.execute(text("SELECT count(*) FROM workspaces"))).scalar_one()
                chat_workspace = (await connection.execute(text("SELECT workspace_id FROM chats"))).scalar_one()
                file_workspace = (await connection.execute(text("SELECT workspace_id FROM files"))).scalar_one()
                revision = (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
                return workspace_count, chat_workspace, file_workspace, revision
        finally:
            await engine.dispose()

    workspace_count, chat_workspace, file_workspace, revision = asyncio.run(verify())
    assert workspace_count == 1
    assert chat_workspace
    assert file_workspace == chat_workspace
    assert revision == "0012"


def _fk_ondelete_map(sync_conn, table_name: str) -> dict[tuple[str, str], list[str | None]]:
    mapping: dict[tuple[str, str], list[str | None]] = {}
    for fk in inspect(sync_conn).get_foreign_keys(table_name):
        key = (fk["constrained_columns"][0], fk["referred_table"])
        mapping.setdefault(key, []).append(fk.get("options", {}).get("ondelete"))
    return mapping


def _seed_skill(sync_conn, skill_id: str, settings: dict) -> None:
    sync_conn.execute(
        text(
            "INSERT INTO skill (id, name, description, category, type, enabled, "
            "prompt_instructions, settings, is_builtin, is_internal) "
            "VALUES (:id, :name, :description, :category, :type, :enabled, "
            ":prompt_instructions, :settings, :is_builtin, :is_internal)"
        ),
        {
            "id": skill_id,
            "name": skill_id,
            "description": "test",
            "category": "tool",
            "type": "content",
            "enabled": True,
            "prompt_instructions": "",
            "settings": json.dumps(settings),
            "is_builtin": True,
            "is_internal": False,
        },
    )


def test_migration_0012_cascades_and_legacy_defaults(tmp_path, monkeypatch):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'defaults-0012.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = _alembic_config(database_url)
    command.upgrade(config, "0011")

    user_id = uuid.uuid4().hex
    chat_id = uuid.uuid4().hex
    msg1_id = uuid.uuid4().hex
    msg2_id = uuid.uuid4().hex
    usage_id = uuid.uuid4().hex
    budget_id = uuid.uuid4().hex

    async def seed():
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(
                    lambda sc: _seed_skill(sc, "image_generation", {"model": "google/gemini-2.0-flash-exp:free"})
                )
                await conn.run_sync(
                    lambda sc: _seed_skill(
                        sc,
                        "sandbox",
                        {"memory_limit": "512m", "cpu_limit": "1.0", "idle_timeout": 600, "exec_timeout": 30},
                    )
                )
                await conn.execute(
                    text(
                        "INSERT INTO users (id, email, username, name, role) "
                        "VALUES (:id, :email, :username, :name, :role)"
                    ),
                    {"id": user_id, "email": "m@quip.dev", "username": "muser", "name": "M", "role": "user"},
                )
                await conn.execute(
                    text("INSERT INTO chats (id, user_id, title) VALUES (:id, :user_id, :title)"),
                    {"id": chat_id, "user_id": user_id, "title": "Migrated chat"},
                )
                await conn.execute(
                    text("INSERT INTO messages (id, chat_id, role, content) VALUES (:id, :chat_id, :role, :content)"),
                    {"id": msg1_id, "chat_id": chat_id, "role": "user", "content": "one"},
                )
                await conn.execute(
                    text(
                        "INSERT INTO messages (id, chat_id, parent_id, role, content) "
                        "VALUES (:id, :chat_id, :parent_id, :role, :content)"
                    ),
                    {"id": msg2_id, "chat_id": chat_id, "parent_id": msg1_id, "role": "assistant", "content": "two"},
                )
                await conn.execute(
                    text(
                        "INSERT INTO usage_log (id, user_id, chat_id, message_id, model, "
                        "prompt_tokens, completion_tokens, cost) "
                        "VALUES (:id, :user_id, :chat_id, :message_id, :model, 1, 1, 0.05)"
                    ),
                    {
                        "id": usage_id,
                        "user_id": user_id,
                        "chat_id": chat_id,
                        "message_id": msg2_id,
                        "model": "test/model",
                    },
                )
                await conn.execute(
                    text(
                        "INSERT INTO budgets (id, user_id, period, limit_usd) VALUES (:id, :user_id, 'monthly', 10.00)"
                    ),
                    {"id": budget_id, "user_id": user_id},
                )
        finally:
            await engine.dispose()

    asyncio.run(seed())
    upgrade_schema(database_url)

    async def verify_and_exercise():
        engine = create_async_engine(database_url)

        @event.listens_for(engine.sync_engine, "connect")
        def _enable_fk(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()

        try:
            async with engine.begin() as conn:
                revision = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
                assert revision == SCHEMA_REVISION == "0012"

                img_settings = json.loads(
                    (await conn.execute(text("SELECT settings FROM skill WHERE id = 'image_generation'"))).scalar_one()
                )
                sb_settings = json.loads(
                    (await conn.execute(text("SELECT settings FROM skill WHERE id = 'sandbox'"))).scalar_one()
                )
                assert img_settings["model"] == "google/gemini-2.5-flash-image-preview"
                assert sb_settings == {
                    "memory_limit": "1g",
                    "cpu_limit": "2.0",
                    "idle_timeout": 600,
                    "exec_timeout": 120,
                }

                chats_fks = await conn.run_sync(lambda sc: _fk_ondelete_map(sc, "chats"))
                usage_fks = await conn.run_sync(lambda sc: _fk_ondelete_map(sc, "usage_log"))
                budget_fks = await conn.run_sync(lambda sc: _fk_ondelete_map(sc, "budgets"))
                msg_fks = await conn.run_sync(lambda sc: _fk_ondelete_map(sc, "messages"))
                assert chats_fks[("user_id", "users")] == ["CASCADE"]
                assert usage_fks[("chat_id", "chats")] == ["SET NULL"]
                assert usage_fks[("message_id", "messages")] == ["SET NULL"]
                assert usage_fks[("user_id", "users")] == ["CASCADE"]
                assert budget_fks[("user_id", "users")] == ["CASCADE"]
                assert msg_fks[("parent_id", "messages")] == ["SET NULL"]

                await conn.execute(text("DELETE FROM chats WHERE id = :id"), {"id": chat_id})
                row = (
                    await conn.execute(
                        text("SELECT chat_id, message_id FROM usage_log WHERE id = :id"), {"id": usage_id}
                    )
                ).one()
                assert row == (None, None)

                await conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
                assert (await conn.execute(text("SELECT count(*) FROM usage_log"))).scalar_one() == 0
                assert (await conn.execute(text("SELECT count(*) FROM budgets"))).scalar_one() == 0
        finally:
            await engine.dispose()

    asyncio.run(verify_and_exercise())

    command.downgrade(config, "0011")

    async def verify_downgrade():
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as conn:
                revision = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
                assert revision == "0011"
                chats_fks = await conn.run_sync(lambda sc: _fk_ondelete_map(sc, "chats"))
                usage_fks = await conn.run_sync(lambda sc: _fk_ondelete_map(sc, "usage_log"))
                assert chats_fks[("user_id", "users")] == [None]
                assert usage_fks[("chat_id", "chats")] == [None]
        finally:
            await engine.dispose()

    asyncio.run(verify_downgrade())
    command.upgrade(config, "head")


def test_migration_0012_preserves_custom_skill_settings(tmp_path, monkeypatch):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'custom-0012.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    command.upgrade(_alembic_config(database_url), "0011")

    async def seed():
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(lambda sc: _seed_skill(sc, "image_generation", {"model": "openai/gpt-image-1"}))
                await conn.run_sync(
                    lambda sc: _seed_skill(
                        sc,
                        "sandbox",
                        {"memory_limit": "256m", "cpu_limit": "1.0", "idle_timeout": 600, "exec_timeout": 45},
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(seed())
    upgrade_schema(database_url)

    async def verify():
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as conn:
                img_settings = json.loads(
                    (await conn.execute(text("SELECT settings FROM skill WHERE id = 'image_generation'"))).scalar_one()
                )
                sb_settings = json.loads(
                    (await conn.execute(text("SELECT settings FROM skill WHERE id = 'sandbox'"))).scalar_one()
                )
                assert img_settings["model"] == "openai/gpt-image-1"
                assert sb_settings == {
                    "memory_limit": "256m",
                    "cpu_limit": "2.0",
                    "idle_timeout": 600,
                    "exec_timeout": 45,
                }
        finally:
            await engine.dispose()

    asyncio.run(verify())
