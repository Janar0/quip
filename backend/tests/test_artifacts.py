from uuid import uuid4

import pytest
from sqlalchemy import select

from quip.models.chat import Chat, Message
from quip.models.user import User
from quip.services.artifacts import extract_artifacts
from quip.services.messages_persist import save_assistant_message


def test_extract_artifacts_increments_duplicate_identifiers_and_uses_existing_versions():
    existing_versions = {"sales-chart": 2}
    content = (
        "First draft:\n"
        '<artifact identifier="sales-chart" type="code" title="Chart v3" language="python">print(3)</artifact>\n'
        "Updated draft:\n"
        '<artifact identifier="sales-chart" type="code" title="Chart v4" language="python">print(4)</artifact>\n'
        "Separate summary:\n"
        '<artifact identifier="summary" type="code" title="Summary" language="markdown">hello</artifact>'
    )

    artifacts, cleaned = extract_artifacts(content, existing_versions=existing_versions)

    assert len(artifacts) == 3
    assert [(a["identifier"], a["version"]) for a in artifacts] == [
        ("sales-chart", 3),
        ("sales-chart", 4),
        ("summary", 1),
    ]
    assert existing_versions == {"sales-chart": 2}
    assert "<artifact" not in cleaned


@pytest.mark.asyncio
async def test_save_assistant_message_versions_artifacts_per_chat(app_session_factory):
    async with app_session_factory() as db:
        user = User(email=f"{uuid4()}@test.dev", username=f"u-{uuid4().hex[:12]}", name="Tester")
        db.add(user)
        await db.flush()

        chat_a = Chat(user_id=user.id, title="Chat A")
        chat_b = Chat(user_id=user.id, title="Chat B")
        db.add_all([chat_a, chat_b])
        await db.flush()

        msg_a1 = Message(chat_id=chat_a.id, role="assistant", content="", model="mock")
        msg_a2 = Message(chat_id=chat_a.id, role="assistant", content="", model="mock")
        msg_b1 = Message(chat_id=chat_b.id, role="assistant", content="", model="mock")
        db.add_all([msg_a1, msg_a2, msg_b1])
        await db.commit()

        user_id = user.id
        chat_a_id = str(chat_a.id)
        chat_b_id = str(chat_b.id)
        msg_a1_id = str(msg_a1.id)
        msg_a2_id = str(msg_a2.id)
        msg_b1_id = str(msg_b1.id)

    tag_v1 = '<artifact identifier="sales-chart" type="code" title="Sales 1" language="python">x = 1</artifact>'
    tag_v2 = '<artifact identifier="sales-chart" type="code" title="Sales 2" language="python">x = 2</artifact>'

    await save_assistant_message(
        msg_a1_id,
        chat_a_id,
        user_id,
        f"Here is v1:\n{tag_v1}",
        model="mock",
        session_factory=app_session_factory,
    )
    await save_assistant_message(
        msg_a2_id,
        chat_a_id,
        user_id,
        f"Here is v2:\n{tag_v2}",
        model="mock",
        session_factory=app_session_factory,
    )
    await save_assistant_message(
        msg_b1_id,
        chat_b_id,
        user_id,
        f"Other chat:\n{tag_v1}",
        model="mock",
        session_factory=app_session_factory,
    )

    async with app_session_factory() as db:
        rows = (
            (await db.execute(select(Message).where(Message.id.in_([msg_a1.id, msg_a2.id, msg_b1.id])))).scalars().all()
        )
        by_id = {str(row.id): row for row in rows}

    assert by_id[msg_a1_id].artifacts[0]["identifier"] == "sales-chart"
    assert by_id[msg_a1_id].artifacts[0]["version"] == 1
    assert by_id[msg_a2_id].artifacts[0]["identifier"] == "sales-chart"
    assert by_id[msg_a2_id].artifacts[0]["version"] == 2
    assert by_id[msg_b1_id].artifacts[0]["identifier"] == "sales-chart"
    assert by_id[msg_b1_id].artifacts[0]["version"] == 1
