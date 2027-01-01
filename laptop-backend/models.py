import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import JSON, Boolean, ForeignKey, Integer, LargeBinary, String, Text, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 👥 SQLALCHEMY ORM MODELS
class Base(DeclarativeBase):
    pass

class UserModel(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    password_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # email verification
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # optional MFA (email OTP)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_otp_code: Mapped[Optional[str]] = mapped_column(String(6), nullable=True)
    mfa_otp_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # password reset (email OTP)
    password_reset_otp: Mapped[Optional[str]] = mapped_column(String(6), nullable=True)
    password_reset_otp_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

class UserSessionModel(Base):
    """One sign-in to laptop-frontend (its id is in the session cookie), so admins can see who is
    signed in. Ended on sign-out; a session past SESSION_MAX_AGE is over too."""
    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

class UserChatModel(Base):
    __tablename__ = "user_chats"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), default="New Chat")
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    # Set when the owner deletes it; hidden everywhere, restorable from Deleted until purged.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Collections whose documents answers in this chat also search (ids as strings).
    collection_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

class MessageModel(Base):
    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_chats.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    # Answers only: 1 = like, -1 = dislike, NULL = not rated.
    feedback: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Answers only: what the user said was wrong (with 👎), used when the answer is regenerated.
    feedback_comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Answers only: how often this answer was regenerated (replaced in place).
    regenerations: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Answers only: the versions Regenerate replaced, oldest first ({content, feedback, created_at}),
    # so they can still be read.
    earlier_versions: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    # Answers only: whether the web was searched, the sources used ({title, url}) and the suggested
    # follow-up questions, so they're still there after a reload.
    web_searched: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    web_sources: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    follow_ups: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

class ChatDocumentModel(Base):
    """A file (or pasted text) added to a chat as context, kept so every signed-in user can see and open it."""
    __tablename__ = "chat_documents"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_chats.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    chunks: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    # sha256 of `data`: the same content again in the same chat is a duplicate, not re-embedded.
    sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Per chat and filename; a changed file with the same name is the next version and replaces
    # the previous one's chunks in Milvus.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # embedding → ready | failed; an older version becomes replaced.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ready", server_default="ready")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    # Set when deleted (its Milvus chunks are removed then); restorable until purged.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

class CollectionModel(Base):
    """A named set of uploaded documents that any chat can be pointed at."""
    __tablename__ = "collections"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class CollectionDocumentModel(Base):
    __tablename__ = "collection_documents"
    collection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_documents.id", ondelete="CASCADE"), primary_key=True)


class AnswerCacheModel(Base):
    """Which stored answer to reuse, for anyone (answer_reuse.py). The text stays in messages."""
    __tablename__ = "answer_cache"
    model_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    # sha256 of the normalised question and of what else shapes its answer (conversation, documents).
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class WebPageModel(Base):
    """Text of a web page read for an earlier answer, searched again later (past_searches.py)."""
    __tablename__ = "web_pages"
    url: Mapped[str] = mapped_column(Text, primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    published: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
