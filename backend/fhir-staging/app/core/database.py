import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import BigInteger, Sequence as SASequence, event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

StagingBase = declarative_base()

_sqlite_compat_installed = False


def _configure_sqlite_compat() -> None:
    """Simulate Postgres sequences and BigInteger PKs on SQLite dev DBs."""
    global _sqlite_compat_installed
    if _sqlite_compat_installed:
        return

    for table in StagingBase.metadata.tables.values():
        for col in table.columns:
            sd = col.server_default
            if sd is None:
                continue
            arg = getattr(sd, "arg", None)
            if arg is not None and type(arg).__name__ == "next_value":
                col.server_default = None

    @event.listens_for(StagingBase, "before_insert", propagate=True)
    def _simulate_sqlite_keys(mapper, connection, target) -> None:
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
        pk_cols = list(mapper.local_table.primary_key.columns)
        if len(pk_cols) == 1 and isinstance(pk_cols[0].type, BigInteger):
            pk_col = pk_cols[0]
            if getattr(target, pk_col.name, None) is None:
                next_pk = connection.execute(
                    text(f"SELECT COALESCE(MAX({pk_col.name}), 0) + 1 FROM {mapper.local_table.name}")
                ).scalar()
                setattr(target, pk_col.name, int(next_pk or 1))

    _sqlite_compat_installed = True


def _install_query_listeners(engine) -> None:
    """Instrument every statement this engine executes.

    Attached once per engine, this covers the whole repository layer from one
    place — the alternative (timing each query at each call site) would rot.
    Emits:

      - `db.query` at DEBUG for every statement, when logging.sql_echo is on
      - `db.slow_query` at WARNING for anything over logging.slow_query_ms

    Listeners bind to the *sync* engine underneath the async one, which is
    where SQLAlchemy's cursor events actually fire.
    """
    slow_ms = settings.logging.slow_query_ms
    echo = settings.logging.sql_echo

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("_query_start", []).append(time.perf_counter())

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        stack = conn.info.get("_query_start")
        if not stack:
            return
        duration_ms = round((time.perf_counter() - stack.pop()) * 1000, 2)

        if duration_ms >= slow_ms:
            logger.warning(
                "Slow query",
                extra={
                    "event": "db.slow_query",
                    "duration_ms": duration_ms,
                    "threshold_ms": slow_ms,
                    # Statement only — never the bound parameters, which here
                    # are staged medical-record data.
                    "statement": " ".join(statement.split())[:500],
                },
            )
        elif echo:
            logger.debug(
                "Query executed",
                extra={
                    "event": "db.query",
                    "duration_ms": duration_ms,
                    "statement": " ".join(statement.split())[:500],
                },
            )


class Database:
    def __init__(self, db_url: str):
        self.db_url = db_url
        self.engine = create_async_engine(db_url, echo=False)
        self.session_maker = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        _install_query_listeners(self.engine)

    async def init_dev_sqlite(self) -> None:
        if self.engine.dialect.name == "sqlite" and ":memory:" not in self.db_url:
            _configure_sqlite_compat()
            async with self.engine.begin() as conn:
                await conn.run_sync(StagingBase.metadata.create_all)
            logger.info("Initialized local SQLite schema for fhir-staging development mode.")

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
