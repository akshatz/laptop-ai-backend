"""Document collections, and the ones each chat searches.

Revision ID: d2b7c4e9a135
Revises: a8f4c2d6e913
"""
from alembic import op
import sqlalchemy as sa

revision = "d2b7c4e9a135"
down_revision = "a8f4c2d6e913"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "collections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "collection_documents",
        sa.Column("collection_id", sa.Uuid(), sa.ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("chat_documents.id", ondelete="CASCADE"), primary_key=True),
    )
    op.add_column("user_chats", sa.Column("collection_ids", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_chats", "collection_ids")
    op.drop_table("collection_documents")
    op.drop_table("collections")
