"""Answers that may be reused for the same question.

Revision ID: e3c8d5f0b246
Revises: d2b7c4e9a135
"""
from alembic import op
import sqlalchemy as sa

revision = "e3c8d5f0b246"
down_revision = "d2b7c4e9a135"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "answer_cache",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("model_id", sa.String(100), primary_key=True),
        sa.Column("question_hash", sa.String(64), primary_key=True),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("answer_cache")
