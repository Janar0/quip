"""Tests for cascading chat/user deletion and file artifact cleanup."""

import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import quip.models  # noqa: F401
from quip.database import Base, get_db
from quip.main import app
from quip.models.budget import Budget
from quip.models.chat import Chat, Message
from quip.models.file import File
from quip.models.usage import UsageLog
from quip.models.user import User
from quip.services.auth import create_access_token


@pytest.fixture
async def fk_env(tmp_upload_dir):
    """Provide an isolated SQLite DB with PRAGMA foreign_keys=ON and AsyncClient."""
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_fk(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    previous_override = app.dependency_overrides.get(get_db)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, session_factory, tmp_upload_dir

    if previous_override is not None:
        app.dependency_overrides[get_db] = previous_override
    else:
        app.dependency_overrides.pop(get_db, None)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.mark.asyncio
async def test_delete_chat_with_usage_log_and_reply_chain_preserves_usage_and_cleans_files(fk_env):
    client, session_factory, upload_dir = fk_env

    user = User(
        email="owner@test.dev",
        username="owner",
        name="Owner",
        role="user",
    )
    async with session_factory() as db:
        db.add(user)
        await db.flush()

        chat = Chat(user_id=user.id, title="Chat with usage and files")
        db.add(chat)
        await db.flush()

        msg1 = Message(chat_id=chat.id, role="user", content="First")
        db.add(msg1)
        await db.flush()

        msg2 = Message(chat_id=chat.id, parent_id=msg1.id, role="assistant", content="Second")
        db.add(msg2)
        await db.flush()

        usage = UsageLog(
            user_id=user.id,
            chat_id=chat.id,
            message_id=msg2.id,
            model="test/model",
            prompt_tokens=10,
            completion_tokens=20,
            cost=Decimal("0.05"),
        )
        db.add(usage)

        file_id = uuid.uuid4()
        storage_path = f"{user.id}/{file_id}.pdf"
        file_record = File(
            id=file_id,
            user_id=user.id,
            chat_id=chat.id,
            filename="report.pdf",
            content_type="application/pdf",
            file_type="document",
            storage_path=storage_path,
        )
        db.add(file_record)
        await db.commit()
        user_id, chat_id, usage_id = user.id, chat.id, usage.id

    upload_file = upload_dir / storage_path
    upload_file.parent.mkdir(parents=True, exist_ok=True)
    upload_file.write_bytes(b"%PDF-1.4")

    extracted_dir = upload_dir / str(user_id) / "extracted" / str(file_id)
    extracted_dir.mkdir(parents=True, exist_ok=True)
    (extracted_dir / "img_1.png").write_bytes(b"png")

    headers = {"Authorization": f"Bearer {create_access_token(str(user_id), 'user')}"}
    res = await client.delete(f"/api/chats/{chat_id}", headers=headers)
    assert res.status_code == 204

    async with session_factory() as db:
        preserved = (await db.execute(select(UsageLog).where(UsageLog.id == usage_id))).scalar_one()
        assert preserved.chat_id is None
        assert preserved.message_id is None
        assert preserved.cost == Decimal("0.05")
        assert (await db.execute(select(Chat).where(Chat.id == chat_id))).scalar_one_or_none() is None
        assert (await db.execute(select(File).where(File.id == file_id))).scalar_one_or_none() is None

    assert not upload_file.exists()
    assert not extracted_dir.exists()


@pytest.mark.asyncio
async def test_delete_user_with_usage_log_and_budget_succeeds(fk_env):
    client, session_factory, _upload_dir = fk_env

    admin = User(email="admin@test.dev", username="admin", name="Admin", role="admin")
    target = User(email="target@test.dev", username="target", name="Target", role="user")
    async with session_factory() as db:
        db.add_all([admin, target])
        await db.flush()

        budget = Budget(user_id=target.id, period="monthly", limit_usd=Decimal("10.00"))
        chat = Chat(user_id=target.id, title="Target chat")
        db.add_all([budget, chat])
        await db.flush()

        msg = Message(chat_id=chat.id, role="user", content="Hello")
        db.add(msg)
        await db.flush()

        usage = UsageLog(
            user_id=target.id,
            chat_id=chat.id,
            message_id=msg.id,
            model="test/model",
            prompt_tokens=5,
            completion_tokens=5,
            cost=Decimal("0.05"),
        )
        db.add(usage)
        await db.commit()
        admin_id, target_id = admin.id, target.id

    admin_headers = {"Authorization": f"Bearer {create_access_token(str(admin_id), 'admin')}"}
    res = await client.delete(f"/api/admin/users/{target_id}", headers=admin_headers)
    assert res.status_code == 204

    async with session_factory() as db:
        assert (await db.execute(select(User).where(User.id == target_id))).scalar_one_or_none() is None
        assert (await db.execute(select(Chat).where(Chat.user_id == target_id))).scalars().all() == []
        assert (await db.execute(select(Budget).where(Budget.user_id == target_id))).scalars().all() == []
        assert (await db.execute(select(UsageLog).where(UsageLog.user_id == target_id))).scalars().all() == []
