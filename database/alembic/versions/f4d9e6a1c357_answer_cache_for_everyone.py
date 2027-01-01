"""answer_cache is shared by everyone and keyed on the conversation and documents too. Its rows only
point at messages, so the table is recreated empty.

Revision ID: f4d9e6a1c357
Revises: e3c8d5f0b246
"""
from alembic import op
import sqlalchemy as sa

revision = "f4d9e6a1c357"
down_revision = "e3c8d5f0b246"
branch_labels = None
depends_on = None


def _create(*keys) -> None:
    op.create_table(
        "answer_cache", *keys,
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False, server_default="0"),
    )


def upgrade() -> None:
    op.drop_table("answer_cache")
    _create(sa.Column("model_id", sa.String(100), primary_key=True),
            sa.Column("key_hash", sa.String(64), primary_key=True))


def downgrade() -> None:
    op.drop_table("answer_cache")
    _create(sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("model_id", sa.String(100), primary_key=True),
            sa.Column("question_hash", sa.String(64), primary_key=True))
