"""FastAPI application entry point."""

from __future__ import annotations
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.models.database import AsyncSessionLocal, init_db
from app.routes import auth, chat, documents, tools, profile
from app.services.auth_service import seed_fixed_users
from app.services.document_service import recover_stale_processing_documents

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting TinniTalluGPT backend...")
    await init_db()
    async with AsyncSessionLocal() as db:
        await seed_fixed_users(db)
        recovered = await recover_stale_processing_documents(db)
        if recovered:
            logger.info("Recovered %d stale processing document(s) on startup.", recovered)
    # Ensure upload directory exists
    os.makedirs(settings.upload_dir, exist_ok=True)
    os.makedirs(settings.chroma_db_path, exist_ok=True)
    logger.info("Database initialized. Upload dir: %s", settings.upload_dir)
    if not settings.groq_api_key:
        logger.warning("⚠  GROQ_API_KEY is not set. Chat features will not work.")
    if settings.secret_key == "change-me-to-a-random-secret":
        logger.error(
            "🚨 CRITICAL: SECRET_KEY is set to the insecure default value! "
            "Every server restart will invalidate ALL existing user sessions because the "
            "token signature key changes. Set SECRET_KEY to a stable random value in "
            "Render > Environment Variables. Generate one with: "
            "python -c \"import secrets; print(secrets.token_hex(32))\""
        )
    if settings.app_env == "production":
        logger.info(
            "Production mode — CORS origins: %s | Session TTL: %dh",
            settings.allowed_origins_list,
            settings.session_expire_hours,
        )
    yield
    logger.info("Shutting down TinniTalluGPT backend.")


app = FastAPI(
    title="TinniTalluGPT API",
    description="Backend API for TinniTalluGPT AI assistant.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.app_env != "production" else None,
    redoc_url=None,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_origin_regex=r"^https://[a-zA-Z0-9-]+\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Global error handlers
@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def generic_error_handler(request: Request, exc: Exception):
    logger.error("Unhandled error: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected error occurred. Please try again."},
    )


# Routes
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(documents.router)
app.include_router(tools.router)
app.include_router(profile.router)


@app.get("/health")
async def health():
    s = get_settings()
    db_type = "sqlite" if s.async_database_url.startswith("sqlite") else "postgresql"
    return {
        "status": "ok",
        "app_env": s.app_env,
        "database": db_type,
        "model": s.groq_model,
        "api_key_configured": bool(s.groq_api_key),
        "secret_key_configured": bool(s.secret_key and s.secret_key != "change-me-to-a-random-secret"),
    }
