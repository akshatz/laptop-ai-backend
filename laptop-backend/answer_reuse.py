"""Reuses an earlier answer to the same question, anyone's, instead of asking the model again.

The key holds everything that shapes an answer: the question, the conversation before it and the
documents searched, plus the model. So a follow-up only matches after an identical conversation, and
nobody gets an answer built from something they didn't have themselves. Kept ANSWER_REUSE_HOURS
(0 = off); never for questions whose answer moves (markets, news, weather, "today") and never a
👎 answer. The answer_cache table only points at the stored answer."""
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

import web_search
from models import AnswerCacheModel, ChatDocumentModel, CollectionDocumentModel, MessageModel, UserChatModel

REUSE_HOURS = float(os.environ.get("ANSWER_REUSE_HOURS", "24"))
NOTE = "(Reused from an answer to the same question on "
_MOVES = re.compile(r"\b(today|tonight|tomorrow|yesterday|now|current(ly)?|latest|recent(ly)?|live|news|"
                    r"headlines?|weather|forecast|scores?|prices?|rates?|this (week|month|year))\b", re.IGNORECASE)


def moves(question: str, previous: str | None = None) -> bool:
    """Whether the answer changes with time, so nothing stored should stand in for a new look."""
    return bool(_MOVES.search(question)) or web_search.about_market(question, previous)


async def _key(db: AsyncSession, chat: UserChatModel, question: str, history: list) -> str | None:
    """None when this question's answer mustn't be reused."""
    previous = next((m.content for m in reversed(history) if m.type == "human"), None)
    if REUSE_HOURS <= 0 or moves(question, previous):
        return None
    ids = [uuid.UUID(str(i)) for i in chat.collection_ids or []]
    shared = select(CollectionDocumentModel.document_id).where(CollectionDocumentModel.collection_id.in_(ids))
    documents = (await db.execute(
        select(ChatDocumentModel.filename, ChatDocumentModel.sha256, ChatDocumentModel.id, ChatDocumentModel.status)
        .where(or_(ChatDocumentModel.chat_id == chat.id, ChatDocumentModel.id.in_(shared)),
               ChatDocumentModel.deleted_at.is_(None))
    )).all()
    # Still being added: what the answer can see is about to change.
    if any(status == "embedding" for *_, status in documents):
        return None
    shaped_by = [
        _same(question),
        [[m.type, _same(m.content.split("\n\n" + NOTE)[0])] for m in history],
        sorted({f"{name}:{digest or id}" for name, digest, id, status in documents if status == "ready"}),
    ]
    return hashlib.sha256(json.dumps(shaped_by).encode()).hexdigest()


def _same(text: str) -> str:
    return " ".join(text.split()).rstrip(" ?.!").lower()


async def find(db: AsyncSession, chat: UserChatModel, question: str, history: list) -> MessageModel | None:
    """The answer that may stand in for a new one, or None."""
    key = await _key(db, chat, question, history)
    if not key:
        return None
    answer = await db.scalar(
        select(MessageModel)
        .join(AnswerCacheModel, AnswerCacheModel.message_id == MessageModel.id)
        .join(UserChatModel, UserChatModel.id == MessageModel.chat_id)
        .where(AnswerCacheModel.model_id == chat.model_id, AnswerCacheModel.key_hash == key,
               UserChatModel.deleted_at.is_(None),
               AnswerCacheModel.created_at >= datetime.now(timezone.utc) - timedelta(hours=REUSE_HOURS))
    )
    if not answer or answer.feedback == -1:
        return None
    # The question may have been edited since.
    asked = await db.scalar(select(MessageModel.content).where(
        MessageModel.chat_id == answer.chat_id, MessageModel.role == "user",
        MessageModel.created_at < answer.created_at).order_by(MessageModel.created_at.desc()).limit(1))
    if asked is None or _same(asked) != _same(question):
        return None
    await db.execute(update(AnswerCacheModel).where(AnswerCacheModel.message_id == answer.id)
                     .values(hits=AnswerCacheModel.hits + 1))
    return answer


async def remember(db: AsyncSession, chat: UserChatModel, question: str, history: list,
                   answer: MessageModel) -> None:
    """Records a complete, real answer. The caller commits."""
    if NOTE in answer.content:
        return
    key = await _key(db, chat, question, history)
    if not key:
        return
    values = {"message_id": answer.id, "created_at": datetime.now(timezone.utc), "hits": 0}
    await db.execute(insert(AnswerCacheModel).values(model_id=chat.model_id, key_hash=key, **values)
                     .on_conflict_do_update(index_elements=["model_id", "key_hash"], set_=values))


async def disliked(db: AsyncSession, message: MessageModel) -> None:
    """👎 drops the answer, and the original of a reused copy. The entry doesn't come back on
    Regenerate: that answer is shaped by the person's comment. The caller commits."""
    original = message.content.split("\n\n" + NOTE)[0]
    await db.execute(delete(AnswerCacheModel).where(or_(
        AnswerCacheModel.message_id == message.id,
        AnswerCacheModel.message_id.in_(select(MessageModel.id).where(MessageModel.content == original)))))


def text(answer: MessageModel) -> str:
    return f"{answer.content}\n\n{NOTE}{answer.created_at:%d %b}. ↻ Regenerate for a new one.)"
