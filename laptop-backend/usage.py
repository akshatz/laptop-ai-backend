"""Counts for "My usage" (everyone, their own) and the KPI page (admins, everyone's).

Only totals: no questions, answers or names. Chats in Deleted are counted until they are purged.
Response times aren't stored, so there are none here."""

from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import ChatDocumentModel, MessageModel, UserChatModel
from schemas import UsageDay, UsageModel, UsageReport

# Days are the family's, not UTC's.
ZONE = "Asia/Kolkata"


async def report(db: AsyncSession, days: int, user_id=None, max_regenerations: int = 0,
                 unanswered: tuple[str, ...] = ()) -> UsageReport:
    """The last `days` days for one user, or for everyone when `user_id` is None. `unanswered` are
    the starts of replies that are not an answer (stopped, nothing found)."""
    days = max(1, min(days, 365))
    since = datetime.now(timezone.utc) - timedelta(days=days)

    def scope(model):
        return [model.created_at >= since] + ([model.user_id == user_id] if user_id else [])

    is_question = MessageModel.role == "user"
    is_answer = MessageModel.role == "assistant"

    def count(*conditions):
        return func.count(case((conditions[0] if len(conditions) == 1 else conditions[0] & conditions[1], 1)))

    # The model writes "couldn't" with either apostrophe.
    reply = func.replace(MessageModel.content, "\u2019", "'")
    failed = or_(*(reply.startswith(start) for start in unanswered)) if unanswered else reply.is_(None)

    totals = (await db.execute(select(
        count(is_question), count(is_answer), count(is_answer, failed),
        count(is_answer, MessageModel.web_searched.is_(True)),
        count(is_answer, MessageModel.regenerations > 0),
        count(is_answer, MessageModel.regenerations >= (max_regenerations or 10**9)),
        count(is_answer, MessageModel.feedback == 1), count(is_answer, MessageModel.feedback == -1),
        func.count(MessageModel.chat_id.distinct()), func.count(MessageModel.user_id.distinct()),
    ).where(*scope(MessageModel)))).one()

    day = func.date(func.timezone(ZONE, MessageModel.created_at))
    by_day = (await db.execute(
        select(day, count(is_question), func.count(MessageModel.user_id.distinct()))
        .where(*scope(MessageModel)).group_by(day).order_by(day.desc())
    )).all()

    # "fast-ai" and "fast-ai:latest" are one model: Ollama's default tag is left off.
    by_model: Counter = Counter()
    for model_id, answers in (await db.execute(
        select(UserChatModel.model_id, func.count())
        .join(MessageModel, MessageModel.chat_id == UserChatModel.id)
        .where(*scope(MessageModel), is_answer)
        .group_by(UserChatModel.model_id)
    )).all():
        by_model[model_id.removesuffix(":latest")] += answers

    documents = (await db.execute(select(func.count()).select_from(ChatDocumentModel).where(
        *scope(ChatDocumentModel), ChatDocumentModel.status != "replaced"))).scalar_one()

    keys = ("questions", "answers", "unanswered", "web_searches", "regenerated", "at_limit",
            "likes", "dislikes", "chats", "active_users")
    return UsageReport(
        days=days, documents=documents, **dict(zip(keys, totals)),
        by_day=[UsageDay(date=d, questions=q, users=u) for d, q, u in by_day],
        by_model=[UsageModel(model_id=m, answers=a) for m, a in by_model.most_common()],
    )
