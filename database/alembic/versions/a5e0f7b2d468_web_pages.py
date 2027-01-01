"""Web pages read for earlier answers, so later searches can use them.

Revision ID: a5e0f7b2d468
Revises: f4d9e6a1c357
"""
from alembic import op
import sqlalchemy as sa

revision = "a5e0f7b2d468"
down_revision = "f4d9e6a1c357"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "web_pages",
        sa.Column("url", sa.Text(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("published", sa.String(10), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("web_pages")
