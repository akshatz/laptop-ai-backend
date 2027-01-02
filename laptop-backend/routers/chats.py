import asyncio
import hashlib
import json
import logging
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import List
from urllib.parse import quote
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import and_, case, delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, defer
import answer_chart
import answer_reuse
import chat_service
import citations
import db
import file_text
import market_data
import past_searches
import research
import stock_csv
import tracing
import usage
import web_search
from db import get_db
from models import ChatDocumentModel, MessageModel, UserChatModel, UserModel
from sessions import current_user
from routers import collections
from routers.admin import admin_user
from schemas import (UsageReport, 
    ChatCollections,
    QuestionEdit,
    SearchResult,
    MAX_DOCUMENTS_PER_INGEST, ChatCreate, ChatDocumentResponse, ChatResponse, DocumentIngest, DocumentIngestResponse,
    DeletedChat, DeletedDocument, DocumentItem, FeedbackDashboard, TrashResponse, UploadedDocument, FeedbackItem, FeedbackModelStats, MessageCreate, MessageFeedback, MessageResponse,
)

router = APIRouter()
log = logging.getLogger(__name__)

# Questions allowed per chat; 0 (default) = no limit. 1 makes every question a new chat, so small
# models can't mix in earlier topics, at the cost of follow-up questions.
MAX_QUESTIONS_PER_CHAT = int(os.environ.get("MAX_QUESTIONS_PER_CHAT", "0"))
# Factual questions (the WEB/NO decision says WEB) are answered only from the chat's documents and
# web results, and with nothing found the model isn't asked at all (NO_SOURCES_REPLY). Requests
# that need no facts from the web (recipes, writing, translation, maths, greetings) still use the
# model's own knowledge. false = factual answers may draw on the model's knowledge too.
ANSWER_FROM_SOURCES_ONLY = os.environ.get("ANSWER_FROM_SOURCES_ONLY", "true").lower() not in ("false", "0", "no")
NO_SOURCES_REPLY = "I couldn't find this in your documents or on the web."
# Regenerations allowed per answer (2: first answer + 2 more, like Open WebUI's Regenerate Limit
# Function); 0 = no limit.
MAX_REGENERATIONS = int(os.environ.get("MAX_REGENERATIONS", "2"))
# Deleted chats and documents stay restorable this many days, then are removed for good.
TRASH_DAYS = int(os.environ.get("TRASH_DAYS", "30"))

async def _optional_user(request: Request, db: AsyncSession = Depends(get_db)) -> UserModel | None:
    try:
        return await current_user(request, db)
    except HTTPException:
        return None

# Who may use the paid cloud models: "admins" (default) or "all" signed-in users.
CLOUD_MODELS_FOR = os.environ.get("CLOUD_MODELS_FOR", "admins").strip().lower()

def _may_use_cloud(user: UserModel) -> bool:
    return CLOUD_MODELS_FOR == "all" or user.role == "admin"

def _check_model_allowed(model: str, user: UserModel) -> None:
    """Cloud models spend paid credit: only for CLOUD_MODELS_FOR, and only the ones offered (403
    otherwise)."""
    if chat_service.is_cloud_model(model) and (
        not _may_use_cloud(user) or model not in chat_service.list_cloud_models()
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Model '{model}' is not available to you.")

@router.get("/models")
async def list_models(user: UserModel | None = Depends(_optional_user)):
    """Chat models available in Ollama, for the /ui model dropdown, plus the cloud models for
    CLOUD_MODELS_FOR (admins by default)."""
    try:
        models = await chat_service.list_chat_models()
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Ollama unavailable: {exc}")
    if user and _may_use_cloud(user):
        models += chat_service.list_cloud_models()
    return {"default": chat_service.DEFAULT_CHAT_MODEL, "models": models,
            "max_questions_per_chat": MAX_QUESTIONS_PER_CHAT, "max_regenerations": MAX_REGENERATIONS}

async def _own_chat(chat_id: uuid.UUID, user: UserModel, db: AsyncSession) -> UserChatModel:
    """The chat if it belongs to the signed-in user; someone else's chat is a 404 too, so chat ids
    can't be probed."""
    query = await db.execute(
        select(UserChatModel).where(UserChatModel.id == chat_id, UserChatModel.user_id == user.id,
                                    UserChatModel.deleted_at.is_(None))
    )
    chat = query.scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat not found.")
    return chat

@router.get("/chats", response_model=List[ChatResponse])
async def list_chats(user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    query = await db.execute(
        select(UserChatModel).where(UserChatModel.user_id == user.id, UserChatModel.deleted_at.is_(None))
        .order_by(UserChatModel.updated_at.desc())
    )
    chats = query.scalars().all()
    return [ChatResponse.model_validate(c).model_copy(update={"answering": c.id in _RUNNING}) for c in chats]

SEARCH_RESULTS = 20

@router.get("/search", response_model=List[SearchResult])
async def search_chats(q: str = "", user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Your chats whose title or messages match `q` (Postgres full-text search: all the words,
    "a phrase", -word), one result per chat: title matches first, then the newest messages. Deleted
    chats aren't searched."""
    q = q.strip()[:200]
    if not q:
        return []
    mine = (UserChatModel.user_id == user.id, UserChatModel.deleted_at.is_(None))
    query = func.websearch_to_tsquery("english", q)
    headline = func.ts_headline("english", MessageModel.content, query,
                                'StartSel="", StopSel="", MaxWords=18, MinWords=8')
    titles = (await db.execute(
        select(UserChatModel.id, UserChatModel.title)
        .where(*mine, UserChatModel.title.icontains(q, autoescape=True))
        .order_by(UserChatModel.created_at.desc()).limit(SEARCH_RESULTS)
    )).all()
    matches = (await db.execute(
        select(UserChatModel.id, UserChatModel.title, headline)
        .join(MessageModel, MessageModel.chat_id == UserChatModel.id)
        .where(*mine, func.to_tsvector("english", MessageModel.content).op("@@")(query))
        .order_by(MessageModel.created_at.desc()).limit(200)
    )).all()
    found: dict = {}
    for chat_id, title, snippet in [*((i, t, "") for i, t in titles), *matches]:
        result = found.setdefault(chat_id, SearchResult(chat_id=chat_id, title=title, snippet=snippet))
        result.snippet = result.snippet or snippet
    return list(found.values())[:SEARCH_RESULTS]

@router.post("/chats", response_model=ChatResponse, status_code=status.HTTP_201_CREATED)
async def create_chat(payload: ChatCreate, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    new_chat = UserChatModel(
        user_id=user.id,
        title=payload.title,
        model_id=payload.model_id,
    )
    db.add(new_chat)
    await db.commit()
    await db.refresh(new_chat)

    return new_chat

@router.put("/chats/{chat_id}/collections", response_model=ChatResponse)
async def set_chat_collections(chat_id: uuid.UUID, payload: ChatCollections, user: UserModel = Depends(current_user),
                               db: AsyncSession = Depends(get_db)):
    """Which collections' documents answers in this chat search, besides its own."""
    chat = await _own_chat(chat_id, user, db)
    chat.collection_ids = [str(i) for i in dict.fromkeys(payload.collection_ids)]
    await db.commit()
    return chat

@router.delete("/chats/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(chat_id: uuid.UUID, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Moves one of your chats to Deleted (deleted_at), with its messages and documents; restorable
    until purged (TRASH_DAYS). Its chunks leave Milvus first, so answers stop using its documents;
    if that fails nothing is deleted (502). Someone else's chat is a 404."""
    chat = await _own_chat(chat_id, user, db)
    try:
        await asyncio.to_thread(chat_service.vector_store.delete, expr=f"chat_id == {_milvus_str(str(chat_id))}")
    except Exception as exc:
        log.warning("Deleting chunks of chat %s failed: %s", chat_id, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="Could not remove the chat's documents from search. Nothing was deleted; try again.")
    chat.deleted_at = datetime.now(timezone.utc)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.get("/chats/{chat_id}/messages", response_model=List[MessageResponse])
async def list_messages(chat_id: uuid.UUID, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _own_chat(chat_id, user, db)

    query = await db.execute(
        select(MessageModel).where(MessageModel.chat_id == chat_id).order_by(MessageModel.created_at)
    )
    question, answers = "", []
    for message in query.scalars().all():
        answers.append(_out(message, question))
        if message.role == "user":
            question = message.content
    return answers

@router.put("/chats/{chat_id}/messages/{message_id}/feedback", response_model=MessageResponse)
async def rate_message(chat_id: uuid.UUID, message_id: uuid.UUID, payload: MessageFeedback,
                       user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Like/dislike an answer in one of the user's own chats (questions can't be rated). The first
    rating is final: changing or clearing it is a 409 (Regenerate gives a new, unrated answer)."""
    await _own_chat(chat_id, user, db)
    query = await db.execute(
        select(MessageModel).where(MessageModel.id == message_id, MessageModel.chat_id == chat_id,
                                   MessageModel.role == "assistant")
    )
    message = query.scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Answer not found.")
    if message.feedback is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This answer is already rated.")
    if payload.rating is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose 👍 or 👎.")
    message.feedback = payload.rating
    message.feedback_comment = (payload.comment or "").strip() or None
    if payload.rating == -1:
        await answer_reuse.disliked(db, message)
    await db.commit()
    await db.refresh(message)
    asked = (await db.execute(
        select(MessageModel.content).where(MessageModel.chat_id == chat_id, MessageModel.role == "user",
                                           MessageModel.created_at < message.created_at)
        .order_by(MessageModel.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    return _out(message, asked or "")

@router.get("/feedback", response_model=FeedbackDashboard)
async def feedback_dashboard(days: int = 30, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Likes/dislikes on answers over the last `days` days: totals, per model and the latest rated
    answers with their question. Admins (users.role == "admin") see everyone's, others their own."""
    days = max(1, min(days, 365))
    everyone = user.role == "admin"
    since = datetime.now(timezone.utc) - timedelta(days=days)
    scope = [MessageModel.role == "assistant", MessageModel.created_at >= since]
    if not everyone:
        scope.append(MessageModel.user_id == user.id)

    likes = func.count(case((MessageModel.feedback == 1, 1)))
    dislikes = func.count(case((MessageModel.feedback == -1, 1)))
    rows = (await db.execute(
        select(UserChatModel.model_id, func.count(), likes, dislikes)
        .join(UserChatModel, UserChatModel.id == MessageModel.chat_id)
        .where(*scope).group_by(UserChatModel.model_id).order_by(func.count().desc())
    )).all()
    by_model = [FeedbackModelStats(model_id=m, answers=a, likes=l, dislikes=d) for m, a, l, d in rows]

    # The question an answer replied to: the latest user message before it in the same chat.
    Question = aliased(MessageModel)
    question = (
        select(Question.content)
        .where(Question.chat_id == MessageModel.chat_id, Question.role == "user",
               Question.created_at <= MessageModel.created_at)
        .order_by(Question.created_at.desc()).limit(1).correlate(MessageModel).scalar_subquery()
    )
    recent = (await db.execute(
        select(MessageModel, UserChatModel.title, UserChatModel.model_id, UserModel.name, question)
        .join(UserChatModel, UserChatModel.id == MessageModel.chat_id)
        .join(UserModel, UserModel.id == UserChatModel.user_id)
        .where(*scope, MessageModel.feedback.is_not(None))
        .order_by(MessageModel.created_at.desc()).limit(100)
    )).all()

    return FeedbackDashboard(
        scope="everyone" if everyone else "mine",
        days=days,
        answers=sum(s.answers for s in by_model),
        likes=sum(s.likes for s in by_model),
        dislikes=sum(s.dislikes for s in by_model),
        by_model=by_model,
        recent=[FeedbackItem(message_id=m.id, chat_id=m.chat_id, chat_title=title, model_id=model_id,
                             user_name=name, question=q, answer=m.content, rating=m.feedback,
                             comment=m.feedback_comment,
                             created_at=m.created_at)
                for m, title, model_id, name, q in recent],
    )

@router.post("/chats/{chat_id}/documents", response_model=DocumentIngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_document(chat_id: uuid.UUID, payload: DocumentIngest, background: BackgroundTasks,
                          user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """
    Splits each given text into chunks, embeds them via Ollama, and upserts
    them into Milvus tagged with this chat_id so /messages can later retrieve
    only chunks relevant to this chat. Limited to MAX_DOCUMENTS_PER_INGEST
    documents per call to keep a single request bounded.
    """
    if not payload.documents:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one document is required.")
    if len(payload.documents) > MAX_DOCUMENTS_PER_INGEST:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"At most {MAX_DOCUMENTS_PER_INGEST} documents can be ingested per request.",
        )

    await _own_chat(chat_id, user, db)

    files = [
        (item, (item.source or f"Pasted text {i}.txt"), "text/plain; charset=utf-8", item.text.encode())
        for i, item in enumerate(payload.documents, start=1)
    ]
    # Pasted texts get generated names, so only identical content counts as the same document.
    return await _ingest(chat_id, user, files, db, background, versioned=False)

async def _ingest(chat_id: uuid.UUID, user: UserModel, files: list, db: AsyncSession,
                  background: BackgroundTasks, versioned: bool = True) -> DocumentIngestResponse:
    """Stores each (item, filename, content_type, original bytes) in chat_documents as `embedding`
    and returns at once; _embed then adds the chunks to Milvus (collection
    chat_service.MILVUS_COLLECTION, tagged with the chat id) in the background, and the client
    polls /documents for the status. Content already in this chat (same sha256, not failed or
    replaced) is a duplicate and isn't added again. With `versioned`, a file whose name is already
    in the chat with other content is its next version and replaces that one's chunks."""
    existing = (await db.execute(
        select(ChatDocumentModel).where(ChatDocumentModel.chat_id == chat_id,
                                        ChatDocumentModel.status.in_(("embedding", "ready")),
                                        ChatDocumentModel.deleted_at.is_(None))
    )).scalars().all()
    by_hash = {d.sha256: d for d in existing if d.sha256}
    latest_version: dict[str, int] = {}
    for d in (await db.execute(
        select(ChatDocumentModel.filename, func.max(ChatDocumentModel.version))
        .where(ChatDocumentModel.chat_id == chat_id).group_by(ChatDocumentModel.filename)
    )).all():
        latest_version[d[0]] = d[1]

    results, jobs = [], []
    for item, filename, content_type, data in files:
        filename = filename[:255]
        digest = hashlib.sha256(data).hexdigest()
        same = by_hash.get(digest)
        if same:
            results.append(UploadedDocument(id=same.id, filename=same.filename, version=same.version, status="duplicate"))
            continue
        version = latest_version.get(filename, 0) + 1 if versioned else 1
        row = ChatDocumentModel(
            chat_id=chat_id, user_id=user.id, filename=filename, content_type=content_type[:100],
            size_bytes=len(data), chunks=0, data=data, sha256=digest, version=version, status="embedding",
        )
        db.add(row)
        by_hash[digest] = row
        latest_version[filename] = version
        jobs.append((row, item))
    await db.commit()

    for row, item in jobs:
        results.append(UploadedDocument(id=row.id, filename=row.filename, version=row.version, status="embedding"))
    background.add_task(_embed, chat_id, [(row.id, row.filename, row.version, item) for row, item in jobs], versioned)
    return DocumentIngestResponse(documents_ingested=len(jobs), documents=results)

def _milvus_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

async def _embed(chat_id: uuid.UUID, jobs: list, versioned: bool) -> None:
    """Background part of _ingest, with its own DB session (the request's is closed by now). A new
    version first removes the chunks Milvus holds for that filename in this chat (chunks carry only
    chat_id and source), then adds its own; older rows become `replaced`. A failure marks the
    document `failed` with the error and leaves the others alone."""
    async with db.AsyncSessionLocal() as session:
        for doc_id, filename, version, item in jobs:
            try:
                if versioned and version > 1:
                    expr = f"chat_id == {_milvus_str(str(chat_id))} and source == {_milvus_str(filename)}"
                    await asyncio.to_thread(chat_service.vector_store.delete, expr=expr)
                if not item.text and file_text.is_image(filename):
                    row = await session.get(ChatDocumentModel, doc_id)
                    item = DocumentItem(text=await file_text.read_image(filename, row.data), source=filename)
                chunks = chat_service.chunk_documents(chat_id, [item])
                await chat_service.vector_store.aadd_documents(chunks)
            except Exception as exc:
                log.warning("Embedding %s (chat %s) failed: %s", filename, chat_id, exc)
                await session.execute(update(ChatDocumentModel).where(ChatDocumentModel.id == doc_id)
                                      .values(status="failed", error=str(exc)[:500]))
                await session.commit()
                continue
            await session.execute(update(ChatDocumentModel).where(ChatDocumentModel.id == doc_id)
                                  .values(status="ready", chunks=len(chunks), error=None))
            if versioned and version > 1:
                await session.execute(
                    update(ChatDocumentModel)
                    .where(ChatDocumentModel.chat_id == chat_id, ChatDocumentModel.filename == filename,
                           ChatDocumentModel.version < version, ChatDocumentModel.status == "ready")
                    .values(status="replaced")
                )
            await session.commit()

MAX_FILE_BYTES = 10 * 1024 * 1024

@router.post("/chats/{chat_id}/files", response_model=DocumentIngestResponse, status_code=status.HTTP_201_CREATED)
async def upload_files(chat_id: uuid.UUID, background: BackgroundTasks, files: list[UploadFile] = File(...),
                       user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Same as /documents, from uploaded files (PDF, .docx, text; see file_text.py): up to
    MAX_DOCUMENTS_PER_INGEST files of at most 10 MB each. Every file is checked before any is
    added, so one bad file adds nothing."""
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one file is required.")
    if len(files) > MAX_DOCUMENTS_PER_INGEST:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"At most {MAX_DOCUMENTS_PER_INGEST} files can be added at once.",
        )
    await _own_chat(chat_id, user, db)

    items = []
    for upload in files:
        name = upload.filename or "file"
        data = await upload.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=f"{name}: larger than 10 MB.")
        try:
            # Pictures are read by the vision model in the background (_embed), so the text is empty here.
            text = "" if file_text.is_image(name) else file_text.extract_text(name, data)
            item = DocumentItem(text=text, source=name)
        except file_text.UnsupportedFile as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        items.append((item, name, upload.content_type or "application/octet-stream", data))

    return await _ingest(chat_id, user, items, db, background)

@router.post("/stocks/recommendations")
async def stock_recommendations(file: UploadFile = File(...), user: UserModel = Depends(current_user)):
    """Your CSV of stocks back with a `recommendation` column (see stock_csv.py). Nothing is stored."""
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Larger than 10 MB.")
    try:
        content = await stock_csv.add_recommendations(data)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return Response(content, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="recommendations.csv"'})

@router.get("/documents", response_model=List[ChatDocumentResponse])
async def list_documents(all: bool = False, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Your own documents across all your chats, newest first (the file contents aren't sent).
    `?all=true` lists everyone's, with the owner's name: documents are visible to every signed-in
    user. Other people's chats stay private, so their documents come without the chat (id and
    title) and without the owner's email; admins (users.role == "admin") get those too."""
    query = (
        select(ChatDocumentModel, UserChatModel.title, UserModel.name, UserModel.email)
        .join(UserChatModel, UserChatModel.id == ChatDocumentModel.chat_id)
        .join(UserModel, UserModel.id == ChatDocumentModel.user_id)
        # The files themselves (up to 10 MB each) stay in the database: this is only the list.
        .options(defer(ChatDocumentModel.data))
        .order_by(ChatDocumentModel.created_at.desc())
    )
    query = query.where(ChatDocumentModel.deleted_at.is_(None), UserChatModel.deleted_at.is_(None))
    if not all:
        query = query.where(ChatDocumentModel.user_id == user.id)
    documents = []
    for d, title, name, email in (await db.execute(query)).all():
        mine = d.user_id == user.id
        details = mine or user.role == "admin"
        documents.append(ChatDocumentResponse(
            id=d.id, chat_id=d.chat_id if details else None, chat_title=title if details else None,
            filename=d.filename, content_type=d.content_type,
            size_bytes=d.size_bytes, chunks=d.chunks, version=d.version, status=d.status, error=d.error,
            created_at=d.created_at, owner_id=d.user_id, owner_name=name, owner_email=email if details else None,
            mine=mine, sha256=d.sha256,
        ))
    return documents

@router.get("/documents/{document_id}/file")
async def open_document(document_id: uuid.UUID, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """The original file, shown in the browser where it can (PDF, text). Every signed-in user can
    open any document that /documents?all=true lists. A deleted document, or one in a deleted
    chat, opens only for its owner (from Deleted) and for admins; for anyone else it's a 404."""
    query = select(ChatDocumentModel).where(ChatDocumentModel.id == document_id)
    if user.role != "admin":
        listed = and_(
            ChatDocumentModel.deleted_at.is_(None),
            exists().where(UserChatModel.id == ChatDocumentModel.chat_id, UserChatModel.deleted_at.is_(None)),
        )
        query = query.where(or_(ChatDocumentModel.user_id == user.id, listed))
    query = await db.execute(query)
    doc = query.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    # Served with its own type, but never as HTML/SVG (scripts would run on this origin).
    safe_type = doc.content_type
    if any(t in safe_type for t in ("html", "svg", "xml", "javascript")):
        safe_type = "text/plain; charset=utf-8"
    return Response(
        content=doc.data, media_type=safe_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(doc.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )

@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: uuid.UUID, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Deletes a document: your own, or anyone's for admins. Someone else's is a 404: seeing and
    opening a document doesn't let you delete it.
    While it is still embedding it's a 409, since the background task would add its chunks after
    the delete. If it's the copy answers use (ready), its chunks leave Milvus first; chunks carry
    only chat_id and source, so other live documents with the same name in the chat (pasted texts
    share names) are deleted with it and embedded again from their stored originals. Older,
    replaced or failed copies have no chunks, so only the row goes."""
    query = select(ChatDocumentModel).where(ChatDocumentModel.id == document_id, ChatDocumentModel.deleted_at.is_(None))
    if user.role != "admin":
        query = query.where(ChatDocumentModel.user_id == user.id)
    doc = (await db.execute(query)).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.status == "embedding":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="This document is still being added. Try again once it's ready.")
    if doc.status == "ready":
        expr = f"chat_id == {_milvus_str(str(doc.chat_id))} and source == {_milvus_str(doc.filename)}"
        try:
            await asyncio.to_thread(chat_service.vector_store.delete, expr=expr)
            same_name = (await db.execute(
                select(ChatDocumentModel).where(ChatDocumentModel.chat_id == doc.chat_id,
                                                ChatDocumentModel.filename == doc.filename,
                                                ChatDocumentModel.status == "ready",
                                                ChatDocumentModel.deleted_at.is_(None),
                                                ChatDocumentModel.id != doc.id)
            )).scalars().all()
            for other in same_name:
                text = (await file_text.read_image(other.filename, other.data) if file_text.is_image(other.filename)
                        else file_text.extract_text(other.filename, other.data))
                item = DocumentItem(text=text, source=other.filename)
                await chat_service.vector_store.aadd_documents(chat_service.chunk_documents(doc.chat_id, [item]))
        except Exception as exc:
            log.warning("Deleting chunks of %s (chat %s) failed: %s", doc.filename, doc.chat_id, exc)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                                detail="Could not remove the document from search. Nothing was deleted; try again.")
    doc.deleted_at = datetime.now(timezone.utc)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

async def _purge_old(user: UserModel, db: AsyncSession) -> None:
    """Removes for good the user's chats and documents deleted more than TRASH_DAYS ago."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=TRASH_DAYS)
    await db.execute(delete(UserChatModel).where(UserChatModel.user_id == user.id,
                                                 UserChatModel.deleted_at < cutoff))
    await db.execute(delete(ChatDocumentModel).where(ChatDocumentModel.user_id == user.id,
                                                     ChatDocumentModel.deleted_at < cutoff))
    await db.commit()

@router.get("/trash", response_model=TrashResponse)
async def list_trash(user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Your deleted chats and documents, newest deletion first, after purging those older than
    TRASH_DAYS. Documents of a deleted chat come back with it, so only documents deleted on their
    own (their chat still exists) are listed separately."""
    await _purge_old(user, db)
    doc_count = (select(func.count()).where(ChatDocumentModel.chat_id == UserChatModel.id)
                 .correlate(UserChatModel).scalar_subquery())
    chats = (await db.execute(
        select(UserChatModel, doc_count)
        .where(UserChatModel.user_id == user.id, UserChatModel.deleted_at.is_not(None))
        .order_by(UserChatModel.deleted_at.desc())
    )).all()
    docs = (await db.execute(
        select(ChatDocumentModel, UserChatModel.title)
        .join(UserChatModel, UserChatModel.id == ChatDocumentModel.chat_id)
        .where(ChatDocumentModel.user_id == user.id, ChatDocumentModel.deleted_at.is_not(None),
               UserChatModel.deleted_at.is_(None))
        .order_by(ChatDocumentModel.deleted_at.desc())
    )).all()
    return TrashResponse(
        purge_after_days=TRASH_DAYS,
        chats=[DeletedChat(id=c.id, title=c.title, model_id=c.model_id, created_at=c.created_at,
                           deleted_at=c.deleted_at, documents=n) for c, n in chats],
        documents=[DeletedDocument(id=d.id, chat_id=d.chat_id, chat_title=title, filename=d.filename,
                                   size_bytes=d.size_bytes, version=d.version, created_at=d.created_at,
                                   deleted_at=d.deleted_at) for d, title in docs],
    )

def _item_for(doc: ChatDocumentModel) -> DocumentItem:
    """The stored original as an item for _embed (pictures are read there, so their text is empty)."""
    text = "" if file_text.is_image(doc.filename) else file_text.extract_text(doc.filename, doc.data)
    return DocumentItem(text=text, source=doc.filename)

@router.post("/chats/{chat_id}/restore", response_model=ChatResponse)
async def restore_chat(chat_id: uuid.UUID, background: BackgroundTasks,
                       user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Brings a deleted chat back with its messages; its live documents (not deleted on their own,
    ready before) are embedded again from the stored originals in the background."""
    chat = (await db.execute(select(UserChatModel).where(
        UserChatModel.id == chat_id, UserChatModel.user_id == user.id, UserChatModel.deleted_at.is_not(None)
    ))).scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deleted chat not found.")
    docs = (await db.execute(select(ChatDocumentModel).where(
        ChatDocumentModel.chat_id == chat_id, ChatDocumentModel.deleted_at.is_(None),
        ChatDocumentModel.status == "ready")
    )).scalars().all()
    jobs = [(d.id, d.filename, d.version, _item_for(d)) for d in docs]
    for d in docs:
        d.status = "embedding"
    chat.deleted_at = None
    await db.commit()
    await db.refresh(chat)
    background.add_task(_embed, chat_id, jobs, False)
    return chat

@router.post("/documents/{document_id}/restore", response_model=ChatDocumentResponse)
async def restore_document(document_id: uuid.UUID, background: BackgroundTasks,
                           user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Brings a deleted document back into its chat (409 while the chat itself is deleted: restore
    that instead). A newer live version of the same file in the chat wins, so this one comes back
    as `replaced`; otherwise it's embedded again (replacing an older live version's chunks)."""
    row = (await db.execute(
        select(ChatDocumentModel, UserChatModel)
        .join(UserChatModel, UserChatModel.id == ChatDocumentModel.chat_id)
        .where(ChatDocumentModel.id == document_id, ChatDocumentModel.user_id == user.id,
               ChatDocumentModel.deleted_at.is_not(None))
    )).one_or_none()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deleted document not found.")
    doc, chat = row
    if chat.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Its chat is deleted too. Restore the chat, which brings its documents back.")
    live = (await db.execute(select(ChatDocumentModel).where(
        ChatDocumentModel.chat_id == doc.chat_id, ChatDocumentModel.filename == doc.filename,
        ChatDocumentModel.status.in_(("embedding", "ready")), ChatDocumentModel.deleted_at.is_(None))
    )).scalars().all()
    doc.deleted_at = None
    job = None
    if doc.status == "ready":
        if any(other.version > doc.version for other in live):
            doc.status = "replaced"
        else:
            doc.status = "embedding"
            job = (doc.id, doc.filename, doc.version, _item_for(doc))
    await db.commit()
    if job:
        background.add_task(_embed, doc.chat_id, [job], any(other.version < doc.version for other in live))
    return ChatDocumentResponse(
        id=doc.id, chat_id=doc.chat_id, chat_title=chat.title, filename=doc.filename,
        content_type=doc.content_type, size_bytes=doc.size_bytes, chunks=doc.chunks, version=doc.version,
        status=doc.status, error=doc.error, created_at=doc.created_at, sha256=doc.sha256,
    )

@router.delete("/trash/chats/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def purge_chat(chat_id: uuid.UUID, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Removes one of your deleted chats for good, at once instead of after TRASH_DAYS: its
    messages, its documents (the stored originals) and whatever Milvus holds for it. Only chats
    already in Deleted: a live chat, or someone else's, is a 404, so nothing that wasn't deleted
    first can be removed this way. Milvus goes first; if that fails nothing is removed (502)."""
    chat = (await db.execute(select(UserChatModel).where(
        UserChatModel.id == chat_id, UserChatModel.user_id == user.id, UserChatModel.deleted_at.is_not(None)
    ))).scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deleted chat not found.")
    # Its chunks left Milvus when it was deleted (delete_chat). Deleting again makes sure of it,
    # e.g. for a document that was still being embedded at that moment.
    try:
        await asyncio.to_thread(chat_service.vector_store.delete, expr=f"chat_id == {_milvus_str(str(chat_id))}")
    except Exception as exc:
        log.warning("Purging chunks of chat %s failed: %s", chat_id, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="Could not remove the chat's documents from search. Nothing was removed; try again.")
    # Messages and documents go with it (ON DELETE CASCADE).
    await db.execute(delete(UserChatModel).where(UserChatModel.id == chat_id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.delete("/trash/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def purge_document(document_id: uuid.UUID, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Removes one of your deleted documents for good, at once instead of after TRASH_DAYS: the
    stored original and whatever Milvus holds for it. Only documents already in Deleted (a live
    one, or someone else's, is a 404). Its chunks left Milvus when it was deleted; they're deleted
    again here unless a live document in the same chat has the same name: chunks carry only
    chat_id and source, so those would be the live document's. Milvus goes first; if that fails
    nothing is removed (502)."""
    doc = (await db.execute(
        select(ChatDocumentModel).options(defer(ChatDocumentModel.data)).where(
            ChatDocumentModel.id == document_id, ChatDocumentModel.user_id == user.id,
            ChatDocumentModel.deleted_at.is_not(None))
    )).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deleted document not found.")
    live_namesake = (await db.execute(
        select(ChatDocumentModel.id).where(
            ChatDocumentModel.chat_id == doc.chat_id, ChatDocumentModel.filename == doc.filename,
            ChatDocumentModel.status.in_(("embedding", "ready")), ChatDocumentModel.deleted_at.is_(None)).limit(1)
    )).first()
    if not live_namesake:
        expr = f"chat_id == {_milvus_str(str(doc.chat_id))} and source == {_milvus_str(doc.filename)}"
        try:
            await asyncio.to_thread(chat_service.vector_store.delete, expr=expr)
        except Exception as exc:
            log.warning("Purging chunks of %s (chat %s) failed: %s", doc.filename, doc.chat_id, exc)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                                detail="Could not remove the document from search. Nothing was removed; try again.")
    await db.execute(delete(ChatDocumentModel).where(ChatDocumentModel.id == document_id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

def _no_answer(content: str) -> bool:
    """A stopped answer's placeholder, or "couldn't find" (the model writes it with either apostrophe)."""
    return content == STOPPED_REPLY or content.replace("’", "'").startswith(NO_SOURCES_REPLY.rstrip("."))

def _history(messages: list) -> list:
    """The chat so far as the model sees it. A question without a real answer is left out with it:
    the model copied those replies as its answer to later questions."""
    history = []
    for m in messages:
        if m.role == "assistant" and _no_answer(m.content):
            if history and isinstance(history[-1], HumanMessage):
                history.pop()
            continue
        history.append(AIMessage(content=m.content) if m.role == "assistant" else HumanMessage(content=m.content))
    return history

REPEAT_RETRY_PENALTY = 1.3

@tracing.traced("answer")
async def _generate(*args, **kwargs) -> tuple[str, bool, list[dict]]:
    """_write_answer as one trace, with the answer on it."""
    content, web_searched, web_results = await _write_answer(*args, **kwargs)
    tracing.add_text("response", content, limit=4000)
    return content, web_searched, web_results

async def _write_answer(chat: UserChatModel, question: str, history: list,
                    rejected: tuple[str, str | None] | None = None,
                    on_token=None, found: dict | None = None,
                    on_status=lambda text: None, reused: MessageModel | None = None) -> tuple[str, bool, list[dict]]:
    """One answer to `question`: the chat's document chunks from Milvus, web results when the
    question needs them (web_search.needs_web_search), then the chat's model with `history`
    (sources-only prompt for those factual questions when ANSWER_FROM_SOURCES_ONLY).
    `rejected` = (previous answer, the user's comment) when regenerating an answer rated 👎: both go
    into the context so the new answer doesn't repeat it.
    With `on_token`, the answer is streamed and each piece is passed to it; `found` is filled with
    web_searched/web_results as soon as they're known, so a stopped answer keeps its sources.
    Returns (answer, web_searched, web_results); 502 when Ollama can't be reached."""
    _cancel_suggestions()
    # The internal id only, never a name or email: enough to filter traces by person.
    tracing.current().set_attribute("user_id", str(chat.user_id))
    tracing.add_text("question", question)
    if reused:
        content, web_results = answer_reuse.text(reused), list(reused.web_sources or [])
        if found is not None:
            found.update(web_searched=bool(reused.web_searched), web_results=web_results)
        if on_token:
            on_token(content)
        return content, bool(reused.web_searched), web_results
    on_status("Checking your documents…")
    try:
        with tracing.span("documents") as step:
            expr = f'chat_id == "{chat.id}"'
            if chat.collection_ids:
                async with db.AsyncSessionLocal() as session:
                    shared = await collections.sources(session, chat.collection_ids)
                expr = " or ".join([expr, *(
                    f"(chat_id == {_milvus_str(str(c))} and source == {_milvus_str(f)})" for c, f in shared)])
            retrieved_docs = await chat_service.vector_store.asimilarity_search(question, k=4, expr=expr)
            step.set_attribute("chunks", len(retrieved_docs))
    except Exception:
        retrieved_docs = []
    context_parts = []
    if retrieved_docs:
        context_parts.append("From the chat's documents:\n" + "\n\n".join(doc.page_content for doc in retrieved_docs))

    # The WEB/NO decision (web_search.needs_web_search) says whether the question is about facts
    # that need the web. With ANSWER_FROM_SOURCES_ONLY, a WEB question is answered only from the
    # sources (nothing found → NO_SOURCES_REPLY without asking the model); a NO request (recipes,
    # writing, translation, maths, greetings) may use the model's own knowledge.
    previous = next((m.content for m in reversed(history) if isinstance(m, HumanMessage)), None)
    # Price questions get figures from the market-data service first; they're listed with the web
    # results, so they're cited, shown as sources and held to the sources-only rules alike.
    # Asked to pick stocks, the model made up SELL calls from day changes in news pages.
    if market_data.asks_for_picks(question):
        if on_token:
            on_token(market_data.NO_PICKS_REPLY)
        return market_data.NO_PICKS_REPLY, False, []
    with tracing.span("market_data") as step:
        market = await market_data.lookup(question, market_data.earlier_stock_question(
            [m.content for m in history if isinstance(m, HumanMessage)]) or previous)
        step.set_attribute("sources", len(market))
    if market and market_data.is_enough(question):
        web_searched, web_results = True, market
    else:
        web_searched = await web_search.needs_web_search(question, previous)
        if web_searched:
            on_status("Searching the web and reading pages…")
        companies = [r["company"] for r in market if r.get("company")]
        by_name = {"companies": companies} if companies else {}
        gather = research.gather if research.ENABLED else web_search.search
        web_results = market + (await gather(question, previous, **by_name) if web_searched else [])
        if web_searched:
            web_results = await past_searches.add(question, previous, web_results)
        web_searched = web_searched or bool(market)
    if found is not None:
        found.update(web_searched=web_searched, web_results=web_results)
    if web_results:
        context_parts.append("Web search results:\n" + web_search.as_context(web_results))
    # A plain price question is answered with the figures themselves: the small model garbled them
    # and then said it had found nothing.
    # A chat's documents are searched for every question, so passages found don't mean it is about them.
    if market and market_data.is_enough(question) and not rejected \
            and not (retrieved_docs and market_data.about_document(question)) \
            and not answer_chart.wants_chart(question):
        content = "\n\n".join(f"{r['content']} [{i}]" for i, r in enumerate(market, start=1))
        if on_token:
            on_token(content)
        return content, web_searched, web_results
    strict = ANSWER_FROM_SOURCES_ONLY and web_searched
    if strict and not context_parts:
        return NO_SOURCES_REPLY, web_searched, []
    context = "\n\n".join(context_parts) or "No relevant context found."
    if rejected:
        previous, comment = rejected
        context += (
            "\n\nThe user marked this earlier answer to the same question as bad"
            + (f" and said: \"{comment}\"" if comment else "")
            + ". Don't repeat its mistakes; check the sources above again.\nEarlier answer:\n" + previous
        )

    on_status(f"Reading {len(web_results)} web sources and writing the answer…" if web_results
              else "Writing the answer…")
    chain = chat_service.build_rag_chat_chain(chat.model_id, sources_only=strict)
    asked = question
    if web_results and web_search.asks_direction(question):
        asked += web_search.DIRECTION_HINT
    elif web_results and web_search.is_outlook(question):
        asked += web_search.OUTLOOK_HINT
    if answer_chart.wants_chart(question):
        asked += answer_chart.CHART_HINT
    inputs = {"history": history, "input": asked, "context": context, "today": date.today().isoformat()}
    # Forecast and news answers start with the real price, whatever the model makes of the pages,
    # so a wrong estimate is easy to spot.
    head = "".join(f"{r['content'].splitlines()[0]} [{i}]\n\n" for i, r in enumerate(market, start=1))
    tail = ""
    if market and web_search.asks_direction(question):
        head, tail = _trend_and_price(market)
    try:
        with tracing.span("llm", model=chat.model_id) as step:
            if on_token is None:
                reply = await chain.ainvoke(inputs)
                content = reply.content
                _count_tokens(step, reply)
            else:
                content = ""
                if head:
                    on_token(head)
                async for chunk in chain.astream(inputs):
                    _count_tokens(step, chunk)
                    if chunk.content:
                        if not content:
                            step.add_event("first_token")
                        content += chunk.content
                        on_token(chunk.content)
                if tail:
                    on_token(tail)
    except Exception as exc:
        failed = HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to reach the model '{chat.model_id}': {exc}",
        )
        # Ollama gives up on an answer stuck repeating itself; once more, discouraging repeats. Not
        # streamed: the finished message replaces what the page has shown.
        if "repeat limit" not in str(exc):
            raise failed
        try:
            retry = chat_service.build_rag_chat_chain(chat.model_id, sources_only=strict,
                                                      repeat_penalty=REPEAT_RETRY_PENALTY)
            content = (await retry.ainvoke(inputs)).content
        except Exception:
            raise failed

    return head + citations.repair(_without_stray_refusal(content), web_results) + tail, web_searched, web_results

def _trend_and_price(market: list[dict]) -> tuple[str, str]:
    """What opens and closes an "is it going to rise" answer: the trend, and the price as the last
    line. Both are the market data's own words: the model mixed up the figures."""
    trend, prices = [], []
    for i, source in enumerate(market, start=1):
        lines = source["content"].splitlines()
        at = next((n for n, line in enumerate(lines) if " price on " in line), 0)
        prices.append(f"{lines[at]} [{i}]")
        trend += [f"{line} [{i}]" for line in lines[at + 1:]]
    head = "**Trend (from the market data)**\n\n" + "\n\n".join(trend) + "\n\n" if trend else ""
    return head, "\n\n" + "\n\n".join(prices)


def _count_tokens(step, message) -> None:
    """Token counts, where the model reports them (Ollama does, on the last streamed piece)."""
    usage_data = getattr(message, "usage_metadata", None)
    if usage_data:
        step.set_attribute("input_tokens", usage_data["input_tokens"])
        step.set_attribute("output_tokens", usage_data["output_tokens"])

def _without_stray_refusal(content: str) -> str:
    """Drops a closing "I couldn't find this…" that the small model adds to a real answer, on its
    own line or after the last sentence."""
    text = content.rstrip()
    tail = text[-len(NO_SOURCES_REPLY):].replace("’", "'")
    before = text[:-len(NO_SOURCES_REPLY)].rstrip()
    if tail == NO_SOURCES_REPLY and before.endswith((".", "!", "?", "]")):
        return before
    lines = content.rstrip().split("\n")
    if len(lines) > 1 and _no_answer(lines[-1].strip()):
        return "\n".join(lines[:-1]).rstrip()
    return content

# Streamed answers being generated, by chat (one uvicorn process). The task doesn't depend on the
# request: closing or reloading the page leaves it running, only POST …/stop cancels it.
_RUNNING: dict[uuid.UUID, asyncio.Task] = {}
_JOBS: set[asyncio.Task] = set()
STOPPED_REPLY = "(Stopped before an answer.)"

async def _usage(db: AsyncSession, days: int, user_id=None):
    return await usage.report(db, days, user_id, MAX_REGENERATIONS,
                              (STOPPED_REPLY, NO_SOURCES_REPLY.rstrip(".")))

@router.get("/usage", response_model=UsageReport)
async def my_usage(days: int = 30, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Your own counts over the last `days` days."""
    return await _usage(db, days, user.id)

@router.get("/admin/kpi", response_model=UsageReport, tags=["admin"])
async def kpi(days: int = 30, admin: UserModel = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    """Everyone's counts, for admins."""
    return await _usage(db, days)
# Follow-up suggestions being written. A new question cancels them all: on CPU they would
# otherwise hold up its answer.
_SUGGESTING: set[asyncio.Task] = set()

def _cancel_suggestions() -> None:
    for task in _SUGGESTING:
        task.cancel()

def _web_fields(web_searched: bool, web_results: list[dict]) -> dict:
    """An answer's web search, as stored with it."""
    return {"web_searched": web_searched,
            "web_sources": [{"title": r["title"], "url": r["url"], **({"published": r["published"]} if r.get("published") else {})}
                            for r in web_results]}

def _out(message: MessageModel, question: str) -> MessageResponse:
    """A stored answer with its chart, which is titled and typed after the question."""
    return MessageResponse.model_validate(message).model_copy(update={"question": question})

def _check_not_answering(chat_id: uuid.UUID) -> None:
    if chat_id in _RUNNING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This chat is still being answered.")

def _stream(chat: UserChatModel, question: str, history: list, save, rejected=None, reused=None) -> StreamingResponse:
    """_generate as NDJSON lines: {"type": "status", "text": …} for each step (searching, writing),
    {"type": "token", "text": …} as the model writes, then
    {"type": "done", "message": …} or {"type": "error", "detail": …}. `save(session, content, web)`
    stores the answer and returns the message. A stopped answer is saved with the text so far
    (content "" when there was none yet)."""
    queue: asyncio.Queue = asyncio.Queue()
    parts: list[str] = []
    found = {"web_searched": False, "web_results": []}

    def on_token(text: str) -> None:
        parts.append(text)
        queue.put_nowait({"type": "token", "text": text})

    def on_status(text: str) -> None:
        queue.put_nowait({"type": "status", "text": text})

    generation = asyncio.create_task(_generate(chat, question, history, rejected, on_token, found, on_status, reused))
    _RUNNING[chat.id] = generation

    async def job() -> None:
        try:
            await asyncio.wait([generation])
            content = "".join(parts) if generation.cancelled() else generation.result()[0]
            async with db.AsyncSessionLocal() as session:
                message = await save(session, content, _web_fields(**found))
                reply = _out(message, question)
            queue.put_nowait({"type": "done", "message": reply.model_dump(mode="json")})
        except HTTPException as exc:
            queue.put_nowait({"type": "error", "detail": exc.detail})
        except Exception:
            log.exception("Answering in chat %s failed", chat.id)
            queue.put_nowait({"type": "error", "detail": "Could not answer."})
        finally:
            _RUNNING.pop(chat.id, None)

    task = asyncio.create_task(job())
    _JOBS.add(task)
    task.add_done_callback(_JOBS.discard)

    async def lines():
        while True:
            event = await queue.get()
            yield json.dumps(event) + "\n"
            if event["type"] not in ("token", "status"):
                return

    # X-Accel-Buffering: nginx passes each piece on at once.
    return StreamingResponse(lines(), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"})

@router.post("/chats/{chat_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
async def stop_answer(chat_id: uuid.UUID, user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Stops the streamed answer being generated in one of your chats; what it wrote so far is
    kept. Nothing running is fine too."""
    await _own_chat(chat_id, user, db)
    if chat_id in _RUNNING:
        _RUNNING[chat_id].cancel()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.post("/chats/{chat_id}/suggestions", response_model=List[str])
async def suggest_questions(chat_id: uuid.UUID, user: UserModel = Depends(current_user),
                            db: AsyncSession = Depends(get_db)):
    """Follow-up questions for one of your chats' latest answer, stored with it. Empty when turned
    off, while the chat is being answered, or when a new question interrupts."""
    chat = await _own_chat(chat_id, user, db)
    if not chat_service.FOLLOW_UP_SUGGESTIONS or chat_id in _RUNNING:
        return []
    last = (await db.execute(
        select(MessageModel).where(MessageModel.chat_id == chat_id)
        .order_by(MessageModel.created_at.desc()).limit(2)
    )).scalars().all()
    if len(last) < 2 or last[0].role != "assistant" or last[1].role != "user" \
            or last[0].content in (NO_SOURCES_REPLY, STOPPED_REPLY):
        return []
    answer, asked = last[0], last[1].content
    if answer.follow_ups:
        return answer.follow_ups
    task = asyncio.create_task(chat_service.suggest_follow_ups(chat.model_id, asked, answer.content))
    _SUGGESTING.add(task)
    task.add_done_callback(_SUGGESTING.discard)
    await asyncio.wait([task])
    questions = [] if task.cancelled() else task.result()
    if questions:
        # Not if the answer was regenerated meanwhile.
        await db.execute(update(MessageModel).where(
            MessageModel.id == answer.id, MessageModel.regenerations == answer.regenerations
        ).values(follow_ups=questions))
        await db.commit()
    return questions

@router.post("/chats/{chat_id}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def send_message(chat_id: uuid.UUID, payload: MessageCreate, request: Request, stream: bool = False,
                       user: UserModel = Depends(current_user),
                       db: AsyncSession = Depends(get_db)):
    """
    Persists the user's message, retrieves relevant document chunks for this
    chat from Milvus, runs the chat's history + retrieved context through a
    LangChain chain backed by ChatOllama, then persists and returns the
    assistant reply. `?stream=true` sends it as it's written (_stream).
    """
    chat = await _own_chat(chat_id, user, db)
    request.state.question = payload.content  # for the request's log line (main.py)
    _check_not_answering(chat_id)
    if payload.model and chat_service._with_tag(payload.model) != chat_service._with_tag(chat.model_id):
        if chat_service.is_cloud_model(payload.model):
            _check_model_allowed(payload.model, user)
        else:
            try:
                installed = await chat_service.list_chat_models()
            except Exception as exc:
                raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Ollama unavailable: {exc}")
            if chat_service._with_tag(payload.model) not in installed:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown model '{payload.model}'.")
        chat.model_id = chat_service._with_tag(payload.model)
    # Also covers a chat created with a cloud model_id, or an admin who is no longer one.
    _check_model_allowed(chat.model_id, user)

    query = await db.execute(
        select(MessageModel).where(MessageModel.chat_id == chat_id).order_by(MessageModel.created_at)
    )
    stored = query.scalars().all()
    history = _history(stored)
    if MAX_QUESTIONS_PER_CHAT and sum(m.role == "user" for m in stored) >= MAX_QUESTIONS_PER_CHAT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This chat already has its question. Start a new chat for another one.",
        )

    # Like other chat apps, a chat still called "New Chat" is named after its first question
    # (laptop-frontend's titleFrom shows the same right away).
    if not stored and chat.title == "New Chat":
        question = " ".join(payload.content.split())
        chat.title = question if len(question) <= 60 else question[:57].rstrip() + "…"

    first = not stored
    reused = await answer_reuse.find(db, chat, payload.content, history)

    user_message = MessageModel(
        chat_id=chat_id,
        user_id=chat.user_id,
        role="user",
        content=payload.content,
    )
    db.add(user_message)
    await db.commit()

    if stream:
        owner_id = chat.user_id

        async def save(session: AsyncSession, content: str, web: dict) -> MessageModel:
            message = MessageModel(chat_id=chat_id, user_id=owner_id, role="assistant",
                                   content=content or STOPPED_REPLY, **web)
            # A stopped answer is half an answer: never reused.
            complete = not _RUNNING[chat_id].cancelled()
            session.add(message)
            if complete and content and not _no_answer(content):
                await session.flush()
                await answer_reuse.remember(session, chat, payload.content, history, message)
            await session.execute(update(UserChatModel).where(UserChatModel.id == chat_id)
                                  .values(updated_at=datetime.utcnow()))
            await session.commit()
            await session.refresh(message)
            return message

        return _stream(chat, payload.content, history, save, reused=reused)

    content, web_searched, web_results = await _generate(chat, payload.content, history, reused=reused)

    assistant_message = MessageModel(
        chat_id=chat_id,
        user_id=chat.user_id,
        role="assistant",
        content=content,
        **_web_fields(web_searched, web_results),
    )
    db.add(assistant_message)
    chat.updated_at = datetime.utcnow()
    if not _no_answer(content):
        await db.flush()
        await answer_reuse.remember(db, chat, payload.content, history, assistant_message)
    await db.commit()
    await db.refresh(assistant_message)

    return _out(assistant_message, payload.content)

def _replace_answer(answer: MessageModel, content: str, web: dict) -> None:
    """Puts a regenerated `content` in place of `answer`'s, keeping the replaced version."""
    # Keep the replaced version readable (the ‹ › pager under the answer).
    answer.earlier_versions = [*(answer.earlier_versions or []), {
        "content": answer.content, "feedback": answer.feedback, "created_at": answer.created_at.isoformat(),
    }]
    answer.content = content
    answer.web_searched, answer.web_sources = web["web_searched"], web["web_sources"]
    answer.follow_ups = None
    answer.created_at = datetime.now(timezone.utc)
    answer.feedback = None
    answer.feedback_comment = None
    answer.regenerations += 1

@router.post("/chats/{chat_id}/messages/{message_id}/edit", response_model=MessageResponse)
async def edit_question(chat_id: uuid.UUID, message_id: uuid.UUID, payload: QuestionEdit, request: Request,
                        stream: bool = False,
                        user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Changes the chat's latest question and answers it again. The new answer replaces the old one
    in place, which stays readable with the question it answered. Not limited by MAX_REGENERATIONS:
    the new wording is a new question, with its own regenerations."""
    chat = await _own_chat(chat_id, user, db)
    request.state.question = payload.content
    _check_model_allowed(chat.model_id, user)
    _check_not_answering(chat_id)
    messages = (await db.execute(
        select(MessageModel).where(MessageModel.chat_id == chat_id).order_by(MessageModel.created_at)
    )).scalars().all()
    question_index = max((i for i, m in enumerate(messages) if m.role == "user"), default=None)
    if question_index is None or messages[question_index].id != message_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Only the latest question can be edited.")
    question = messages[question_index]
    # None when the question never got an answer.
    answer = messages[question_index + 1] if question_index + 1 < len(messages) else None
    history = _history(messages[:question_index])
    owner_id, answer_id = chat.user_id, answer.id if answer else None

    async def save(session: AsyncSession, content: str, web: dict) -> MessageModel:
        current = await session.get(MessageModel, answer_id) if answer_id else None
        # Stopped before any text: the old question and answer both stay.
        if current and not content:
            return current
        asked = await session.get(MessageModel, message_id)
        if current:
            old = asked.content
            _replace_answer(current, content, web)
            current.regenerations = 0
            current.earlier_versions = [{**v, "question": v.get("question") or old}
                                        for v in current.earlier_versions]
        else:
            current = MessageModel(chat_id=chat_id, user_id=owner_id, role="assistant",
                                   content=content or STOPPED_REPLY, **web)
            session.add(current)
        asked.content = payload.content
        await session.execute(update(UserChatModel).where(UserChatModel.id == chat_id)
                              .values(updated_at=datetime.utcnow()))
        await session.commit()
        await session.refresh(current)
        return current

    if stream:
        return _stream(chat, payload.content, history, save)

    content, web_searched, web_results = await _generate(chat, payload.content, history)
    saved = await save(db, content, _web_fields(web_searched, web_results))
    return _out(saved, payload.content)

@router.post("/chats/{chat_id}/messages/{message_id}/regenerate", response_model=MessageResponse)
async def regenerate_answer(chat_id: uuid.UUID, message_id: uuid.UUID, stream: bool = False,
                            user: UserModel = Depends(current_user),
                            db: AsyncSession = Depends(get_db)):
    """A new answer to the question before the chat's latest answer, replacing it in place (its
    rating is cleared, `regenerations` counts up). Only the latest answer can be regenerated, at
    most MAX_REGENERATIONS times (409 after that)."""
    chat = await _own_chat(chat_id, user, db)
    _check_model_allowed(chat.model_id, user)
    _check_not_answering(chat_id)
    messages = (await db.execute(
        select(MessageModel).where(MessageModel.chat_id == chat_id).order_by(MessageModel.created_at)
    )).scalars().all()
    if not messages or messages[-1].id != message_id or messages[-1].role != "assistant":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Only the latest answer can be regenerated.")
    answer = messages[-1]
    if MAX_REGENERATIONS and answer.regenerations >= MAX_REGENERATIONS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This answer was already regenerated {answer.regenerations} times.",
        )
    question_index = max((i for i, m in enumerate(messages[:-1]) if m.role == "user"), default=None)
    if question_index is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No question to answer.")
    history = _history(messages[:question_index])

    # A 👎 (and its comment) tells the new answer what was wrong with this one.
    rejected = (answer.content, answer.feedback_comment) if answer.feedback == -1 else None
    if stream:
        async def save(session: AsyncSession, content: str, web: dict) -> MessageModel:
            current = await session.get(MessageModel, message_id)
            # Stopped before any text: the old answer stays, and no regeneration is used up.
            if content:
                _replace_answer(current, content, web)
                await session.execute(update(UserChatModel).where(UserChatModel.id == chat_id)
                                      .values(updated_at=datetime.utcnow()))
                await session.commit()
                await session.refresh(current)
            return current

        return _stream(chat, messages[question_index].content, history, save, rejected)

    content, web_searched, web_results = await _generate(chat, messages[question_index].content, history, rejected)

    _replace_answer(answer, content, _web_fields(web_searched, web_results))
    chat.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(answer)
    return _out(answer, messages[question_index].content)
