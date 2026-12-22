from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import Sequence as SASequence, event, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base

from app.core.logging import get_logger

logger = get_logger(__name__)

FHIRBase = declarative_base()

_sqlite_initialized = False


def _configure_sqlite_compat() -> None:
    """Strip Postgres nextval() defaults and simulate sequences on SQLite dev DBs."""
    global _sqlite_initialized
    if _sqlite_initialized:
        return

    for table in FHIRBase.metadata.tables.values():
        for col in table.columns:
            sd = col.server_default
            if sd is None:
                continue
            arg = getattr(sd, "arg", None)
            if arg is not None and type(arg).__name__ == "next_value":
                col.server_default = None

    @event.listens_for(FHIRBase, "before_insert", propagate=True)
    def _simulate_sequence_on_sqlite(mapper, connection, target) -> None:
        if connection.dialect.name != "sqlite":
            return
        for col in mapper.local_table.columns:
            if isinstance(col.default, SASequence) and getattr(target, col.name, None) is None:
                seq: SASequence = col.default
                start = seq.start or 10000
                inc = seq.increment or 1
                next_val = connection.execute(
                    text(
                        f"SELECT COALESCE(MAX({col.name}), {start - inc}) + {inc} FROM {mapper.local_table.name}"
                    )
                ).scalar()
                setattr(target, col.name, int(next_val or start))

    _sqlite_initialized = True


class Database:
    def __init__(self, db_url: str):
        self.db_url = db_url
        self.engine = create_async_engine(db_url, echo=False)
        self.session_maker = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def create_extensions(self) -> None:
        if self.engine.dialect.name == "postgresql":
            async with self.engine.begin() as conn:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            return

        if self.engine.dialect.name == "sqlite" and ":memory:" not in self.db_url:
            _configure_sqlite_compat()
            async with self.engine.begin() as conn:
                tables = [t for t in FHIRBase.metadata.sorted_tables if not t.name.startswith("terminology")]
                await conn.run_sync(lambda c: FHIRBase.metadata.create_all(c, tables=tables))
            logger.info("Initialized local SQLite schema for fhir-server development mode.")

    async def disconnect(self):
        await self.engine.dispose()

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        session: AsyncSession = self.session_maker()
        try:
            yield session
        except Exception:
            logger.exception("Session rollback because of exception")
            await session.rollback()
            raise
        finally:
            await session.close()
