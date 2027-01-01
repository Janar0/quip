"""Add FK ON DELETE actions and migrate exact legacy skill default settings.

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK_NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}

TABLE_FK_SPECS: dict[str, list[tuple[str, str, str, str]]] = {
    "chats": [
        ("user_id", "users", "id", "CASCADE"),
    ],
    "usage_log": [
        ("chat_id", "chats", "id", "SET NULL"),
        ("message_id", "messages", "id", "SET NULL"),
        ("user_id", "users", "id", "CASCADE"),
    ],
    "budgets": [
        ("user_id", "users", "id", "CASCADE"),
    ],
    "messages": [
        ("parent_id", "messages", "id", "SET NULL"),
    ],
}

LEGACY_SKILL_DEFAULTS: dict[str, dict[str, tuple[object, object]]] = {
    "image_generation": {
        "model": ("google/gemini-2.0-flash-exp:free", "google/gemini-2.5-flash-image-preview"),
    },
    "sandbox": {
        "memory_limit": ("512m", "1g"),
        "cpu_limit": ("1.0", "2.0"),
        "exec_timeout": (30, 120),
    },
}


def _replace_foreign_keys(
    bind,
    table_name: str,
    specs: list[tuple[str, str, str, str]],
    *,
    apply_ondelete: bool,
) -> None:
    existing_fks = sa.inspect(bind).get_foreign_keys(table_name)
    naming_convention = FK_NAMING_CONVENTION if bind.dialect.name == "sqlite" else None

    with op.batch_alter_table(table_name, naming_convention=naming_convention) as batch:
        for local_col, referred_table, referred_col, ondelete in specs:
            new_name = f"fk_{table_name}_{local_col}_{referred_table}"
            for fk in existing_fks:
                if fk["constrained_columns"] == [local_col] and fk["referred_table"] == referred_table:
                    batch.drop_constraint(fk["name"] or new_name, type_="foreignkey")
            batch.create_foreign_key(
                new_name,
                referred_table,
                [local_col],
                [referred_col],
                ondelete=ondelete if apply_ondelete else None,
            )


def _migrate_legacy_skill_defaults(bind) -> None:
    skill = sa.table(
        "skill",
        sa.column("id", sa.String()),
        sa.column("settings", sa.JSON()),
    )
    for skill_id, replacements in LEGACY_SKILL_DEFAULTS.items():
        row = bind.execute(sa.select(skill.c.settings).where(skill.c.id == skill_id)).first()
        if row is None or not isinstance(row[0], dict):
            continue
        updated = dict(row[0])
        changed = False
        for key, (old_value, new_value) in replacements.items():
            current = updated.get(key)
            if type(current) is type(old_value) and current == old_value:
                updated[key] = new_value
                changed = True
        if changed:
            bind.execute(skill.update().where(skill.c.id == skill_id).values(settings=updated))


def upgrade() -> None:
    bind = op.get_bind()
    for table_name, specs in TABLE_FK_SPECS.items():
        _replace_foreign_keys(bind, table_name, specs, apply_ondelete=True)
    _migrate_legacy_skill_defaults(bind)


def downgrade() -> None:
    bind = op.get_bind()
    for table_name, specs in TABLE_FK_SPECS.items():
        _replace_foreign_keys(bind, table_name, specs, apply_ondelete=False)
    # Skill default value updates are intentionally not reverted so operator edits are preserved.
