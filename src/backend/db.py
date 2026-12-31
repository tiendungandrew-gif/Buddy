from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.config import get_settings

engine = create_async_engine(get_settings().sqlalchemy_url, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)
async_session = Session


async def get_session() -> AsyncIterator[AsyncSession]:
    """Dependency cho route. Lọc quyền nằm ở câu SQL, không ở prompt (ARCHITECTURE §6)."""
    async with Session() as session:
        yield session


@asynccontextmanager
async def unit_of_work(session: AsyncSession) -> AsyncIterator[None]:
    """Commit on success, roll back on any error. Unlike `session.begin()` this works on a
    session that already ran reads (SQLAlchemy autobegins), which is how controllers use it."""
    try:
        yield
        await session.commit()
    except BaseException:
        await session.rollback()
        raise
