"""Reuses your own earlier answer to the same question instead of asking the model again.

Deliberately narrow, since a wrong reuse is worse than a slow answer: only a chat's first question
with no documents or collections, the same person and model, within ANSWER_REUSE_HOURS (0 = off),
never for questions whose answer moves (markets, news, weather, "today") and never a 👎 answer.
Regenerate asks the model afresh. The answer_cache table only points at the stored answer."""
import hashlib
import os
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

import web_search
from models import AnswerCacheModel, ChatDocumentModel, MessageModel, UserChatModel

REUSE_HOURS = float(os.environ.get("ANSWER_REUSE_HOURS", "24"))
NOTE = "(Reused from your answer to the same question on "
_MOVES = re.compile(r"\b(today|tonight|tomorrow|yesterday|now|current(ly)?|latest|recent(ly)?|live|news|"
                    r"headlines?|weather|forecast|scores?|prices?|rates?|this (week|month|year))\b", re.IGNORECASE)


def _key(question: str) -> str:
    return hashlib.sha256(" ".join(question.split()).rstrip(" ?.!").lower().encode()).hexdigest()


async def _eligible(db: AsyncSession, chat: UserChatModel, question: str) -> bool:
    if REUSE_HOURS <= 0 or chat.collection_ids or _MOVES.search(question) or web_search.about_market(question):
        return False
    return not await db.scalar(select(exists().where(ChatDocumentModel.chat_id == chat.id)))


async def find(db: AsyncSession, chat: UserChatModel, question: str) -> MessageModel | None:
    """The answer that may stand in for a new one, or None. Call only for a chat's first question."""
    if not await _eligible(db, chat, question):
        return None
    key = _key(question)
    row = (await db.execute(
        select(MessageModel, AnswerCacheModel)
        .join(AnswerCacheModel, AnswerCacheModel.message_id == MessageModel.id)
        .join(UserChatModel, UserChatModel.id == MessageModel.chat_id)
        .where(AnswerCacheModel.user_id == chat.user_id, AnswerCacheModel.model_id == chat.model_id,
               AnswerCacheModel.question_hash == key, UserChatModel.deleted_at.is_(None),
               AnswerCacheModel.created_at >= datetime.now(timezone.utc) - timedelta(hours=REUSE_HOURS))
    )).first()
    if not row or row[0].feedback == -1:
        return None
    answer = row[0]
    # The question may have been edited since.
    asked = await db.scalar(select(MessageModel.content).where(
        MessageModel.chat_id == answer.chat_id, MessageModel.role == "user")
        .order_by(MessageModel.created_at).limit(1))
    if asked is None or _key(asked) != key:
        return None
    await db.execute(update(AnswerCacheModel).where(AnswerCacheModel.message_id == answer.id)
                     .values(hits=AnswerCacheModel.hits + 1))
    return answer


async def remember(db: AsyncSession, chat: UserChatModel, question: str, answer: MessageModel) -> None:
    """Records a complete, real first answer. The caller commits."""
    if NOTE in answer.content or not await _eligible(db, chat, question):
        return
    values = {"message_id": answer.id, "created_at": datetime.now(timezone.utc), "hits": 0}
    await db.execute(insert(AnswerCacheModel)
                     .values(user_id=chat.user_id, model_id=chat.model_id, question_hash=_key(question), **values)
                     .on_conflict_do_update(index_elements=["user_id", "model_id", "question_hash"], set_=values))


def text(answer: MessageModel) -> str:
    return f"{answer.content}\n\n{NOTE}{answer.created_at:%d %b}. ↻ Regenerate for a new one.)"
