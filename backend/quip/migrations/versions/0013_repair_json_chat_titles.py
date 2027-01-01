"""Repair persisted chat titles that contain raw broken title JSON objects.

Revision ID: 0013
Revises: 0012
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from quip.services.title import repair_broken_json_title

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    chats = sa.table(
        "chats",
        sa.column("id", sa.String()),
        sa.column("title", sa.String()),
        sa.column("meta", sa.JSON()),
    )
    rows = bind.execute(sa.select(chats.c.id, chats.c.title, chats.c.meta).where(chats.c.title.like("{%"))).fetchall()
    for chat_id, raw_title, raw_meta in rows:
        repaired = repair_broken_json_title(raw_title)
        if not repaired:
            continue
        new_title, emoji = repaired
        if isinstance(raw_meta, str):
            try:
                meta = json.loads(raw_meta)
            except (json.JSONDecodeError, TypeError, ValueError):
                meta = {}
        elif isinstance(raw_meta, dict):
            meta = dict(raw_meta)
        else:
            meta = {}
        if emoji and not meta.get("emoji"):
            meta["emoji"] = emoji
        bind.execute(chats.update().where(chats.c.id == chat_id).values(title=new_title[:200], meta=meta or None))


def downgrade() -> None:
    # Data repair of malformed chat titles is intentionally preserved on downgrade.
    pass
