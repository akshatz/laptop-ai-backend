"""answers keep their web sources and follow-up questions

Revision ID: a8f4c2d6e913
Revises: d6f1a8c3e527
"""
from alembic import op
import sqlalchemy as sa

revision = "a8f4c2d6e913"
down_revision = "d6f1a8c3e527"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("web_searched", sa.Boolean(), nullable=True))
    op.add_column("messages", sa.Column("web_sources", sa.JSON(), nullable=True))
    op.add_column("messages", sa.Column("follow_ups", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "follow_ups")
    op.drop_column("messages", "web_sources")
    op.drop_column("messages", "web_searched")
