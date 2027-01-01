"""Admin-only views (users.role == "admin")."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db import get_db
from models import UserModel, UserSessionModel
from schemas import PendingUser, SignedInSession
from sessions import SESSION_COOKIE, SESSION_MAX_AGE, current_user, unsign

router = APIRouter(prefix="/admin", tags=["admin"])

# Seen this recently = "active now" in the list.
ACTIVE_WINDOW = timedelta(minutes=5)


async def admin_user(user: UserModel = Depends(current_user)) -> UserModel:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admins only.")
    return user


@router.get("/sessions", response_model=List[SignedInSession])
async def signed_in_sessions(request: Request, admin: UserModel = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    """Who is signed in to laptop-frontend: every session not signed out and younger than
    SESSION_MAX_AGE, most recently seen first. Sessions from before user_sessions existed aren't
    listed (their cookies carry no session id)."""
    now = datetime.now(timezone.utc)
    # The session this request came with; cookies from before user_sessions have none.
    current_sid = (unsign(request.cookies.get(SESSION_COOKIE)) or {}).get("sid")
    rows = (await db.execute(
        select(UserSessionModel, UserModel)
        .join(UserModel, UserModel.id == UserSessionModel.user_id)
        .where(UserSessionModel.ended_at.is_(None),
               UserSessionModel.created_at > now - timedelta(seconds=SESSION_MAX_AGE),
               UserModel.is_active.is_(True))
        .order_by(UserSessionModel.last_seen_at.desc())
    )).all()
    return [
        SignedInSession(
            id=s.id, user_id=u.id, name=u.name, email=u.email, role=u.role,
            signed_in_at=s.created_at, last_seen_at=s.last_seen_at,
            expires_at=s.created_at + timedelta(seconds=SESSION_MAX_AGE),
            active_now=now - s.last_seen_at <= ACTIVE_WINDOW, user_agent=s.user_agent, is_you=u.id == admin.id,
            is_current=str(s.id) == current_sid,
        )
        for s, u in rows
    ]


@router.get("/users/pending", response_model=List[PendingUser])
async def pending_users(admin: UserModel = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    """Accounts waiting for approval (inactive), oldest first. Only fills when SIGNUP_APPROVAL is on,
    or for accounts an admin deactivated."""
    rows = (await db.execute(
        select(UserModel).where(UserModel.is_active.is_(False)).order_by(UserModel.created_at)
    )).scalars().all()
    return [PendingUser(id=u.id, name=u.name, email=u.email, created_at=u.created_at) for u in rows]


@router.post("/users/{user_id}/approve", response_model=PendingUser)
async def approve_user(user_id: uuid.UUID, admin: UserModel = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    """Activates an account so its owner can sign in."""
    user = (await db.execute(select(UserModel).where(UserModel.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such user.")
    user.is_active = True
    await db.commit()
    return PendingUser(id=user.id, name=user.name, email=user.email, created_at=user.created_at)
