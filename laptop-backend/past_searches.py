"""Pages read for earlier answers (anyone's; they're public web pages), added to a new search's
sources. Matched by Postgres full-text search on all of the question's words, kept PAST_SEARCH_DAYS
(0 = off), and never for questions whose answer moves (answer_reuse.moves)."""
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

import answer_reuse
import db
import web_search
from models import WebPageModel

DAYS = float(os.environ.get("PAST_SEARCH_DAYS", "7"))
# On top of the new search's results; short, so they fit the model's context.
MAX_PAGES = 2
CHARS = 1500
log = logging.getLogger(__name__)


async def add(question: str, previous: str | None, results: list[dict]) -> list[dict]:
    """`results` plus matching saved pages; the newly read pages are saved. Never fails an answer."""
    if DAYS <= 0:
        return results
    try:
        async with db.AsyncSessionLocal() as session:
            oldest = datetime.now(timezone.utc) - timedelta(days=DAYS)
            await session.execute(delete(WebPageModel).where(WebPageModel.fetched_at < oldest))
            past = []
            if not answer_reuse.moves(question, previous):
                query = func.plainto_tsquery("english", question)
                text = func.to_tsvector("english", WebPageModel.title + " " + WebPageModel.content)
                rows = await session.scalars(
                    select(WebPageModel)
                    # One word alone ("and the cost?") would match almost anything.
                    .where(func.numnode(query) >= 3, text.op("@@")(query),
                           WebPageModel.url.not_in([r["url"] for r in results]))
                    .order_by(func.ts_rank(text, query).desc()).limit(MAX_PAGES))
                past = [{"title": p.title, "url": p.url, "content": p.content[:CHARS], "published": p.published}
                        for p in rows]
            for r in results:
                if len(r.get("content", "")) >= web_search.MIN_PAGE_CHARS:
                    values = {"title": r.get("title", ""), "content": r["content"],
                              "published": r.get("published"), "fetched_at": datetime.now(timezone.utc)}
                    await session.execute(insert(WebPageModel).values(url=r["url"], **values)
                                          .on_conflict_do_update(index_elements=["url"], set_=values))
            await session.commit()
        return results + past
    except Exception:
        log.warning("Saved web pages unavailable", exc_info=True)
        return results
