"""Authentication service: password hashing, fixed-user seeding, and HTTP-only session cookies."""

from __future__ import annotations
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.database import get_db
from app.models.tables import User

logger = logging.getLogger(__name__)
# NOTE: Do NOT cache settings as a module-level variable — always call get_settings()
# so that SECRET_KEY is read from the environment at token creation/verification time.
# A module-level `settings = get_settings()` would bake in the value at import time,
# which causes all tokens to be invalid after a cold start if SECRET_KEY wasn't yet
# available in the env at import time.

SESSION_COOKIE_NAME = "tinnitallugpt_session"

FIXED_USERS = [
    {"id": "user-priyanshu", "username": "priyanshu", "name": "Priyanshu"},
    {"id": "user-vivek", "username": "vivek", "name": "Vivek"},
]


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not stored_hash or "$" not in stored_hash:
        return False
    try:
        algo, salt, expected_hex = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def _get_configured_password(username: str) -> str:
    s = get_settings()
    if username == "priyanshu":
        return s.priyanshu_password
    if username == "vivek":
        return s.vivek_password
    return ""


async def seed_fixed_users(db: AsyncSession) -> None:
    """Ensure the two fixed users exist and their password hashes match env vars."""
    for spec in FIXED_USERS:
        username = spec["username"]
        raw_password = _get_configured_password(username)

        result = await db.execute(select(User).where(User.username == username))
        user = result.scalar_one_or_none()
        if not user:
            user = await db.get(User, spec["id"])

        if not user:
            user = User(
                id=spec["id"],
                username=username,
                name=spec["name"],
                password_hash=hash_password(raw_password) if raw_password else None,
            )
            db.add(user)
        else:
            user.username = username
            user.name = spec["name"]
            if raw_password:
                if not user.password_hash or not verify_password(raw_password, user.password_hash):
                    user.password_hash = hash_password(raw_password)
            else:
                user.password_hash = None

        if not raw_password:
            logger.warning("%s_PASSWORD is not set in environment; %s cannot log in until configured.", username.upper(), spec["name"])

    await db.commit()

def create_session_token(user_id: str) -> str:
    """Create a signed session token containing user_id and expiration timestamp."""
    s = get_settings()
    if not s.secret_key or s.secret_key == "change-me-to-a-random-secret":
        logger.error(
            "SECRET_KEY is not set or is using the insecure default! "
            "Sessions will not survive server restarts. "
            "Set SECRET_KEY in Render environment variables."
        )
    exp = int(time.time()) + s.session_expire_hours * 3600
    payload = json.dumps({"uid": user_id, "exp": exp}, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(s.secret_key.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    logger.info("Created session token for user %s, expires in %dh", user_id, s.session_expire_hours)
    return f"{payload_b64}.{sig}"


def verify_session_token(token: str) -> Optional[str]:
    """Verify signed session token and return user_id if valid and unexpired."""
    s = get_settings()
    if not token or "." not in token:
        logger.debug("Token verification failed: empty or malformed token")
        return None
    try:
        payload_b64, sig = token.rsplit(".", 1)
        expected_sig = hmac.new(
            s.secret_key.encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            logger.warning(
                "Token signature mismatch — likely caused by a SECRET_KEY change "
                "(e.g. Render restart with a different/unset SECRET_KEY). "
                "User must log in again."
            )
            return None
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        exp = int(data.get("exp", 0))
        now = int(time.time())
        if exp < now:
            logger.info("Token expired at %d, now is %d (delta: %ds)", exp, now, now - exp)
            return None
        uid = data.get("uid")
        return uid if isinstance(uid, str) and uid else None
    except Exception as exc:
        logger.warning("Token verification exception: %s", exc)
        return None


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Resolve the authenticated user from Authorization Bearer header or HTTP-only cookie."""
    auth_header = request.headers.get("authorization", "")
    bearer_token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else None
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)

    if bearer_token:
        token = bearer_token
        auth_source = "bearer"
    elif cookie_token:
        token = cookie_token
        auth_source = "cookie"
    else:
        logger.info(
            "Auth failed (401): neither Bearer token nor '%s' cookie present on %s %s (origin=%s)",
            SESSION_COOKIE_NAME,
            request.method,
            request.url.path,
            request.headers.get("origin", "unknown"),
        )
        raise HTTPException(status_code=401, detail="Not authenticated. Please log in.")

    user_id = verify_session_token(token)
    if not user_id:
        logger.warning(
            "Auth failed (401): invalid or expired %s token on %s %s",
            auth_source,
            request.method,
            request.url.path,
        )
        raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")

    user = await db.get(User, user_id)
    if not user:
        logger.warning("Auth failed (401): %s token had valid uid=%s but user not found in DB", auth_source, user_id)
        raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")

    return user
