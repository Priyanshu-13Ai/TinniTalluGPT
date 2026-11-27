"""Authentication routes: login, logout, and current user."""

from __future__ import annotations
import logging

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.database import get_db
from app.models.tables import User
from app.schemas.schemas import AuthResponse, AuthUserOut, LoginRequest
from app.services.auth_service import (
    SESSION_COOKIE_NAME,
    _get_configured_password,
    create_session_token,
    get_current_user,
    hash_password,
    verify_password,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()

ALLOWED_USERNAMES = {"priyanshu", "vivek"}


@router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    """Authenticate one of the two fixed users and set an HTTP-only session cookie."""
    username = request.username.strip().lower()
    if username not in ALLOWED_USERNAMES:
        raise HTTPException(status_code=401, detail="Invalid account.")

    result = await db.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid account.")

    configured_pw = _get_configured_password(username)
    if not user.password_hash and not configured_pw:
        raise HTTPException(
            status_code=500,
            detail=f"{username.upper()}_PASSWORD is not configured on the server.",
        )

    # Keep stored hash in sync with configured password if DB has stale hash
    if configured_pw and (not user.password_hash or not verify_password(configured_pw, user.password_hash)):
        user.password_hash = hash_password(configured_pw)
        await db.commit()

    if not verify_password(request.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect password. Please try again.")

    token = create_session_token(user.id)
    is_prod = settings.app_env == "production"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="none" if is_prod else "lax",
        secure=is_prod,
        max_age=settings.session_expire_hours * 3600,
        path="/",
    )

    return AuthResponse(
        user=AuthUserOut(
            id=user.id,
            username=user.username or username,
            name=user.name,
            email=user.email,
            avatar_url=user.avatar_url,
            created_at=user.created_at,
        ),
        access_token=token,
    )


@router.post("/logout")
async def logout(response: Response):
    """Clear the HTTP-only session cookie without deleting any database history."""
    is_prod = settings.app_env == "production"
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        samesite="none" if is_prod else "lax",
        secure=is_prod,
    )
    return {"logged_out": True}


@router.get("/me", response_model=AuthUserOut)
async def me(current_user: User = Depends(get_current_user)):
    """Return the currently authenticated user."""
    return AuthUserOut(
        id=current_user.id,
        username=current_user.username or "",
        name=current_user.name,
        email=current_user.email,
        avatar_url=current_user.avatar_url,
        created_at=current_user.created_at,
    )
