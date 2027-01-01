"""Copies Open WebUI's chats, ratings, uploaded files and knowledge collections into laptop-backend's tables.

    python openwebui_import.py            # report only, nothing is written
    python openwebui_import.py --apply

Open WebUI's database is only read. Users are matched by email. A chat keeps Open WebUI's branch on
screen; the other answers and earlier wordings of a question become earlier versions.

A file becomes a document of each chat it was attached to; files of a knowledge collection or of no
chat go to a chat named "Files from Open WebUI". Documents are visible to every signed-in user. The
files are read from --files, so Open WebUI's volume must be mounted (see docs/laptop-backend.md).

It can be run again to pick up newer chats: a chat still as imported is replaced (ratings given in
laptop-frontend are kept), one that was used or deleted there is left alone.
"""

import argparse
import asyncio
import hashlib
import json
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import file_text
from models import (ChatDocumentModel, CollectionDocumentModel, CollectionModel, MessageModel, UserChatModel,
                    UserModel)
from schemas import DocumentItem

# An imported chat's updated_at carries this many microseconds; sending, editing or regenerating in
# laptop-frontend sets a new time, which tells a re-run to leave the chat alone.
IMPORT_MARK = 777
DEFAULT_MODEL = "fast-ai"
# The chat models laptop-backend offers; answers from any other (photo-ai, say) continue on the default.
KNOWN_MODELS = ("llama3.2", "fast-ai", "gemma3:4b")
_DETAILS = re.compile(r"<details\b[^>]*\btype=[^>]*>.*?</details>\s*", re.DOTALL)


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_URL, f"open-webui:{value}")


def _time(seconds) -> datetime:
    return datetime.fromtimestamp(int(seconds or 0), timezone.utc)


def _text(node: dict) -> str:
    content = node.get("content")
    return _DETAILS.sub("", content).strip() if isinstance(content, str) else ""


def _sources(node: dict) -> list[dict]:
    """The web pages behind an answer, once each. Attached files have no web address."""
    found: dict[str, str] = {}
    for source in node.get("sources") or []:
        for meta in source.get("metadata") or []:
            url = str((meta or {}).get("source") or "")
            if url.startswith(("http://", "https://")):
                found.setdefault(url, str(meta.get("title") or url))
    return [{"title": title, "url": url} for url, title in found.items()]


def _branch(nodes: dict, current: str | None) -> list[dict]:
    """The messages on screen: from the current one up to the first, oldest first."""
    if current not in nodes:
        current = max(nodes, key=lambda i: nodes[i].get("timestamp") or 0, default=None)
    path, seen = [], set()
    while current in nodes and current not in seen:
        seen.add(current)
        path.append(nodes[current])
        current = nodes[current].get("parentId")
    return path[::-1]


def convert(chat: dict, ratings: dict[str, tuple[int, str | None]]) -> list[dict]:
    """One Open WebUI chat (its `chat` column) as laptop-backend message rows, oldest first.
    `ratings` maps an Open WebUI message id to (1 or -1, comment)."""
    history = chat.get("history") or {}
    nodes = history.get("messages") or {}
    path = _branch(nodes, history.get("currentId"))
    on_path = {n["id"] for n in path}

    def children(parent_id, role):
        found = [n for n in nodes.values() if n.get("parentId") == parent_id and n.get("role") == role]
        return sorted(found, key=lambda n: n.get("timestamp") or 0)

    def version(node, question=None):
        return {"content": _text(node), "feedback": ratings.get(node["id"], (None,))[0],
                "created_at": _time(node.get("timestamp")).isoformat(), "question": question}

    rows: list[dict] = []
    last = datetime.fromtimestamp(0, timezone.utc)

    def add(node, role, content, **extra):
        nonlocal last
        # A question and its answer can share a second; the app orders by this time.
        last = max(_time(node.get("timestamp")), last + timedelta(milliseconds=1))
        rows.append({"id": _uuid(node["id"]), "role": role, "content": content, "created_at": last, **extra})

    for index, node in enumerate(path):
        if node.get("role") == "user":
            add(node, "user", _text(node) or "(attachment only)")
            # Answered by nothing on screen (stopped, failed): no answer row.
            continue
        question_id = node.get("parentId")
        others = [n for n in children(question_id, "assistant") if n["id"] != node["id"] and _text(n)]
        earlier = [version(n) for n in others]
        question = nodes.get(question_id)
        if question:
            for reworded in children(question.get("parentId"), "user"):
                if reworded["id"] not in on_path:
                    earlier += [version(a, _text(reworded))
                                for a in children(reworded["id"], "assistant") if _text(a)]
        shown = node
        if not _text(node):
            usable = [n for n in others if _text(n)]
            if not usable:
                continue
            shown = usable[-1]
            earlier = [v for v in earlier if v["content"] != _text(shown)]
        sources = _sources(shown)
        rating, comment = ratings.get(shown["id"], (None, None))
        add(shown, "assistant", _text(shown), feedback=rating, feedback_comment=comment,
            earlier_versions=sorted(earlier, key=lambda v: v["created_at"]) or None,
            web_searched=bool(sources), web_sources=sources or None,
            follow_ups=(shown.get("followUps") or None) if index == len(path) - 1 else None)
    return rows


def _model(chat: dict, rows_path_models: list[str]) -> str:
    for name in [*reversed(rows_path_models), *(chat.get("models") or [])]:
        short = str(name).removesuffix(":latest")
        if short in KNOWN_MODELS:
            return short
    return DEFAULT_MODEL


def _rating(data: dict) -> tuple[int, str | None] | None:
    if data.get("rating") not in (1, -1):
        return None
    comment = "; ".join(str(data[k]).strip() for k in ("reason", "comment") if data.get(k))
    return data["rating"], comment or None


async def load_source(connection) -> tuple[list[dict], dict[str, tuple[int, str | None]], int]:
    chats = [dict(r._mapping) for r in await connection.execute(text(
        'SELECT c.id, c.title, c.chat, c.pinned, c.created_at, c.updated_at, u.email '
        'FROM chat c JOIN "user" u ON u.id = c.user_id ORDER BY c.created_at'))]
    for chat in chats:
        if isinstance(chat["chat"], str):
            chat["chat"] = json.loads(chat["chat"])
    ratings, total = {}, 0
    for row in await connection.execute(text("SELECT data, meta FROM feedback ORDER BY updated_at")):
        data, meta = (json.loads(v) if isinstance(v, str) else v or {} for v in row)
        total += 1
        rating = _rating(data)
        if rating and meta.get("message_id"):
            ratings[meta["message_id"]] = rating
    return chats, ratings, total


async def move(db, chats: list[dict], ratings: dict) -> Counter:
    """Writes into `db` (laptop-backend's database) without committing, and counts what happened."""
    users = {email.lower(): user_id for user_id, email in
             await db.execute(select(UserModel.id, func.lower(UserModel.email)))}
    counts: Counter = Counter()
    for source in chats:
        user_id = users.get((source["email"] or "").lower())
        if user_id is None:
            counts["chats skipped: no laptop-backend account"] += 1
            continue
        rows = convert(source["chat"], ratings)
        if not rows:
            counts["chats skipped: empty"] += 1
            continue
        chat_id = _uuid(source["id"])
        existing = await db.get(UserChatModel, chat_id)
        kept: dict[uuid.UUID, tuple] = {}
        if existing:
            if existing.deleted_at or existing.updated_at.microsecond != IMPORT_MARK:
                counts["chats left alone: used or deleted in laptop-frontend"] += 1
                continue
            old = await db.execute(select(MessageModel).where(MessageModel.chat_id == chat_id))
            kept = {m.id: (m.feedback, m.feedback_comment) for m in old.scalars() if m.feedback is not None}
            await db.execute(delete(MessageModel).where(MessageModel.chat_id == chat_id))
        nodes = (source["chat"].get("history") or {}).get("messages") or {}
        models = [n.get("model") for n in sorted(nodes.values(), key=lambda n: n.get("timestamp") or 0)
                  if n.get("model")]
        fields = dict(user_id=user_id, title=(source["title"] or "New Chat")[:255],
                      model_id=_model(source["chat"], models), is_pinned=bool(source["pinned"]),
                      created_at=_time(source["created_at"]),
                      updated_at=_time(source["updated_at"]).replace(microsecond=IMPORT_MARK))
        if existing:
            for name, value in fields.items():
                setattr(existing, name, value)
        else:
            db.add(UserChatModel(id=chat_id, **fields))
        await db.flush()
        for row in rows:
            if row["id"] in kept:
                row["feedback"], row["feedback_comment"] = kept[row["id"]]
            db.add(MessageModel(chat_id=chat_id, user_id=user_id, **row))
            counts["ratings"] += row.get("feedback") is not None
            counts["earlier versions"] += len(row.get("earlier_versions") or [])
        await db.flush()
        counts["chats updated" if existing else "chats added"] += 1
        counts["messages"] += len(rows)
    return counts


async def load_files(connection) -> tuple[list[dict], list[dict]]:
    """Open WebUI's uploaded files and knowledge collections, each with its owner's email."""
    files = [dict(r._mapping) for r in await connection.execute(text(
        'SELECT f.id, f.filename, f.path, f.meta, f.data, f.created_at, u.email '
        'FROM file f JOIN "user" u ON u.id = f.user_id ORDER BY f.created_at'))]
    for file in files:
        for key in ("meta", "data"):
            file[key] = json.loads(file[key]) if isinstance(file[key], str) else file[key] or {}
    knowledge: dict[str, dict] = {}
    for row in await connection.execute(text(
            'SELECT k.id, k.name, u.email, kf.file_id FROM knowledge k JOIN "user" u ON u.id = k.user_id '
            'LEFT JOIN knowledge_file kf ON kf.knowledge_id = k.id')):
        found = knowledge.setdefault(row.id, {"id": row.id, "name": row.name, "email": row.email, "files": []})
        if row.file_id:
            found["files"].append(row.file_id)
    return files, list(knowledge.values())


def _free_name(name: str, taken: set[str]) -> str:
    """A chat's chunks are keyed by filename, so two different files can't share one."""
    stem, suffix, number = Path(name).stem, Path(name).suffix, 2
    while name in taken:
        name, number = f"{stem} ({number}){suffix}", number + 1
    return name


async def move_files(db, files: list[dict], knowledge: list[dict], chats: list[dict],
                     directory: Path) -> tuple[Counter, dict[uuid.UUID, list]]:
    """Adds document and collection rows to `db` without committing. Returns the counts and, per
    chat, the documents still to be embedded (as routers.chats._embed takes them)."""
    users = {email.lower(): user_id for user_id, email in
             await db.execute(select(UserModel.id, func.lower(UserModel.email)))}
    attached = {chat["id"]: json.dumps(chat["chat"]) for chat in chats}
    in_knowledge = {file_id for k in knowledge for file_id in k["files"]}
    counts: Counter = Counter()
    jobs: dict[uuid.UUID, list] = {}
    document_of: dict[str, uuid.UUID] = {}  # Open WebUI file id -> the document a collection lists

    for file in files:
        user_id = users.get((file["email"] or "").lower())
        if user_id is None:
            counts["files skipped: no laptop-backend account"] += 1
            continue
        path = directory / Path(file["path"] or "").name
        if not path.is_file():
            counts["files skipped: not on disk"] += 1
            continue
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        in_chats = [chat_id for chat_id, content in attached.items() if file["id"] in content]
        targets = []
        for chat_id in in_chats:
            chat = await db.get(UserChatModel, _uuid(chat_id))
            if chat and not chat.deleted_at:
                targets.append(chat)
        # First, so a collection lists the copy in the chat made for these files.
        if file["id"] in in_knowledge or not in_chats:
            holder_id = _uuid(f"files:{file['email'].lower()}")
            holder = await db.get(UserChatModel, holder_id)
            if not holder:
                holder = UserChatModel(id=holder_id, user_id=user_id, title="Files from Open WebUI",
                                       model_id=DEFAULT_MODEL, is_pinned=False)
                db.add(holder)
                await db.flush()
            if not holder.deleted_at:
                targets.insert(0, holder)
        if not targets:
            counts["files skipped: their chat isn't in laptop-frontend"] += 1
            continue

        name = (file["meta"].get("name") or file["filename"] or "file")[:240]
        content = file["data"].get("content") or ""
        problem = None
        if not content and not file_text.is_image(name):
            try:
                content = file_text.extract_text(name, data)
            except file_text.UnsupportedFile as exc:
                problem = str(exc)[:500]
        for chat in targets:
            document_id = uuid.uuid5(uuid.NAMESPACE_URL, f"open-webui:{chat.id}:{file['id']}")
            rows = (await db.execute(select(ChatDocumentModel.id, ChatDocumentModel.filename,
                                            ChatDocumentModel.sha256, ChatDocumentModel.status,
                                            ChatDocumentModel.deleted_at)
                                     .where(ChatDocumentModel.chat_id == chat.id))).all()
            mine = next((r for r in rows if r.id == document_id), None)
            same = mine or next((r for r in rows if r.sha256 == sha and not r.deleted_at), None)
            if same:
                document_of.setdefault(file["id"], same.id)
                counts["documents already there"] += 1
                if mine and mine.status != "ready" and not mine.deleted_at and not problem:  # try again
                    jobs.setdefault(chat.id, []).append(
                        (mine.id, mine.filename, 1, DocumentItem(text=content, source=mine.filename)))
                continue
            filename = _free_name(name, {r.filename for r in rows})
            db.add(ChatDocumentModel(
                id=document_id, chat_id=chat.id, user_id=chat.user_id, filename=filename,
                content_type=(file["meta"].get("content_type") or "application/octet-stream")[:100],
                size_bytes=len(data), chunks=0, data=data, sha256=sha,
                status="failed" if problem else "embedding", error=problem,
                created_at=_time(file["created_at"])))
            await db.flush()
            document_of.setdefault(file["id"], document_id)
            counts["documents added"] += 1
            if not problem:
                jobs.setdefault(chat.id, []).append(
                    (document_id, filename, 1, DocumentItem(text=content, source=filename)))

    for source in knowledge:
        user_id = users.get((source["email"] or "").lower())
        if user_id is None:
            counts["collections skipped: no laptop-backend account"] += 1
            continue
        collection_id = _uuid(source["id"])
        if not await db.get(CollectionModel, collection_id):
            db.add(CollectionModel(id=collection_id, user_id=user_id, name=source["name"][:100]))
            await db.flush()
            counts["collections added"] += 1
        for file_id in source["files"]:
            key = (collection_id, document_of.get(file_id))
            if key[1] and not await db.get(CollectionDocumentModel, key):
                db.add(CollectionDocumentModel(collection_id=key[0], document_id=key[1]))
                await db.flush()
    return counts, jobs


async def main(apply: bool, directory: Path) -> None:
    from db import engine  # reads the database credentials from OpenBao

    source = create_async_engine(engine.url.set(database="open_webui"))
    try:
        async with source.connect() as connection:
            chats, ratings, rated = await load_source(connection)
            files, knowledge = await load_files(connection)
        if files and not directory.is_dir():
            raise SystemExit(f"{directory} isn't there: mount Open WebUI's volume (docs/laptop-backend.md).")
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            counts = await move(db, chats, ratings)
            file_counts, jobs = await move_files(db, files, knowledge, chats, directory)
            counts.update(file_counts)
            await (db.commit() if apply else db.rollback())
        if apply and jobs:
            from routers.chats import _embed  # the same embedding as an upload

            for number, (chat_id, waiting) in enumerate(jobs.items(), 1):
                print(f"Embedding {len(waiting)} document(s), chat {number}/{len(jobs)}…", flush=True)
                await _embed(chat_id, waiting, False)
            async with async_sessionmaker(engine)() as db:
                ids = [job[0] for waiting in jobs.values() for job in waiting]
                counts["documents that failed to embed"] = await db.scalar(
                    select(func.count()).select_from(ChatDocumentModel)
                    .where(ChatDocumentModel.id.in_(ids), ChatDocumentModel.status == "failed"))
    finally:
        await source.dispose()
        await engine.dispose()
    print(f"Open WebUI: {len(chats)} chats, {rated} ratings, {len(files)} files, {len(knowledge)} collections")
    for name, number in sorted(counts.items()):
        print(f"  {name}: {number}")
    print("Written." if apply else "Dry run: nothing was written. Use --apply to copy.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true", help="write to laptop-backend's database")
    parser.add_argument("--files", type=Path, default=Path("/open-webui-data/uploads"), help="Open WebUI's uploads")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.files))
