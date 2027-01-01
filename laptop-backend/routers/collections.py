"""Collections: named sets of uploaded documents, picked per chat. Documents are already visible to
every signed-in user, so collections are too; only the owner or an admin changes one. Retrieval
uses the chunks the documents already have in Milvus (routers/chats.py), so nothing is embedded
again, and a new version of a file is picked up by itself."""
import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_db
from models import ChatDocumentModel, CollectionDocumentModel, CollectionModel, UserChatModel, UserModel
from schemas import CollectionCreate, CollectionDocument, CollectionDocuments, CollectionResponse
from sessions import current_user

router = APIRouter()

# A document that still counts: neither it nor its chat is deleted.
_LISTED = (ChatDocumentModel.deleted_at.is_(None), UserChatModel.deleted_at.is_(None))


async def sources(db: AsyncSession, collection_ids: list) -> list[tuple[uuid.UUID, str]]:
    """(chat_id, filename) of every document in those collections: how their chunks are keyed."""
    if not collection_ids:
        return []
    rows = await db.execute(
        select(ChatDocumentModel.chat_id, ChatDocumentModel.filename).distinct()
        .join(CollectionDocumentModel, CollectionDocumentModel.document_id == ChatDocumentModel.id)
        .join(UserChatModel, UserChatModel.id == ChatDocumentModel.chat_id)
        .where(CollectionDocumentModel.collection_id.in_([uuid.UUID(str(i)) for i in collection_ids]), *_LISTED)
    )
    return [tuple(row) for row in rows.all()]


async def _responses(db: AsyncSession, user: UserModel, only: uuid.UUID | None = None) -> list[CollectionResponse]:
    query = (select(CollectionModel, UserModel.name).join(UserModel, UserModel.id == CollectionModel.user_id)
             .order_by(CollectionModel.name))
    if only:
        query = query.where(CollectionModel.id == only)
    found = {
        c.id: CollectionResponse(id=c.id, name=c.name, owner_name=owner, documents=[],
                                 can_edit=c.user_id == user.id or user.role == "admin")
        for c, owner in (await db.execute(query)).all()
    }
    rows = await db.execute(
        select(CollectionDocumentModel.collection_id, ChatDocumentModel.id, ChatDocumentModel.filename)
        .join(ChatDocumentModel, ChatDocumentModel.id == CollectionDocumentModel.document_id)
        .join(UserChatModel, UserChatModel.id == ChatDocumentModel.chat_id)
        .where(CollectionDocumentModel.collection_id.in_(list(found)), *_LISTED)
        .order_by(ChatDocumentModel.filename)
    )
    for collection_id, document_id, filename in rows.all():
        found[collection_id].documents.append(CollectionDocument(id=document_id, filename=filename))
    return list(found.values())


async def _editable(collection_id: uuid.UUID, user: UserModel, db: AsyncSession) -> CollectionModel:
    collection = await db.get(CollectionModel, collection_id)
    if not collection or (collection.user_id != user.id and user.role != "admin"):
        raise HTTPException(status_code=404, detail="Collection not found.")
    return collection


@router.get("/collections", response_model=List[CollectionResponse])
async def list_collections(user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _responses(db, user)


@router.post("/collections", response_model=CollectionResponse, status_code=201)
async def create_collection(payload: CollectionCreate, user: UserModel = Depends(current_user),
                            db: AsyncSession = Depends(get_db)):
    collection = CollectionModel(user_id=user.id, name=payload.name)
    db.add(collection)
    await db.commit()
    return (await _responses(db, user, collection.id))[0]


@router.put("/collections/{collection_id}/documents", response_model=CollectionResponse)
async def set_documents(collection_id: uuid.UUID, payload: CollectionDocuments,
                        user: UserModel = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Replaces the collection's documents."""
    await _editable(collection_id, user, db)
    wanted = set(payload.document_ids)
    listed = set((await db.execute(
        select(ChatDocumentModel.id).join(UserChatModel, UserChatModel.id == ChatDocumentModel.chat_id)
        .where(ChatDocumentModel.id.in_(wanted), *_LISTED)
    )).scalars().all())
    if wanted - listed:
        raise HTTPException(status_code=404, detail="Document not found.")
    await db.execute(delete(CollectionDocumentModel).where(CollectionDocumentModel.collection_id == collection_id))
    db.add_all(CollectionDocumentModel(collection_id=collection_id, document_id=i) for i in wanted)
    await db.commit()
    return (await _responses(db, user, collection_id))[0]


@router.delete("/collections/{collection_id}", status_code=204)
async def delete_collection(collection_id: uuid.UUID, user: UserModel = Depends(current_user),
                            db: AsyncSession = Depends(get_db)):
    """Removes the collection only; its documents stay."""
    collection = await _editable(collection_id, user, db)
    await db.execute(delete(CollectionDocumentModel).where(CollectionDocumentModel.collection_id == collection_id))
    await db.delete(collection)
    await db.commit()
    return Response(status_code=204)
