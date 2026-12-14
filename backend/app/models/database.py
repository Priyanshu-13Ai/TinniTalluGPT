"""SQLite database engine, session setup, and default workspace user."""

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.config import get_settings

settings = get_settings()

engine = create_async_engine(settings.database_url, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    from app.models import tables  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_default_user(db: AsyncSession = Depends(get_db)):
    """Return (or create) the default workspace user without authentication."""
    from app.models.tables import User

    user = await db.get(User, "user-default")
    if not user:
        result = await db.execute(select(User).limit(1))
        user = result.scalar_one_or_none()
    if not user:
        user = User(id="user-default", username="default", name="User")
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return user
