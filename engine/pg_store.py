"""Psycopg-backed Store implementation.

The runtime role must be a non-owner, non-BYPASSRLS role. Migrations run separately.
"""
from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import Iterator

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .store import Store


class PostgresStore(Store):
    """PostgreSQL adapter implementing the same methods as the SQLite Store."""

    is_postgres = True

    def __init__(self, database_url: str, *, min_size: int = 1, max_size: int = 2, timeout: float = 10.0):
        if not database_url or not (
            database_url.startswith(("postgres://", "postgresql://"))
            or "dbname=" in database_url
            or "host=" in database_url
        ):
            raise RuntimeError("A PostgreSQL APP_DATABASE_URL or libpq DSN is required")
        if min_size < 1 or max_size < min_size:
            raise ValueError("Invalid PostgreSQL pool limits")
        self.path = "<postgres>"
        self._tenant_id: ContextVar[str | None] = ContextVar(f"agentsphere_tenant_{id(self)}", default=None)
        self._active_connection: ContextVar[object | None] = ContextVar(
            f"agentsphere_connection_{id(self)}", default=None
        )
        # Open in the background and let Vercel finish importing the ASGI app.
        # The first real query (for example /readyz) waits for a connection using
        # the pool timeout; application initialization itself stays non-blocking.
        self._pool = ConnectionPool(
            conninfo=database_url, min_size=min_size, max_size=max_size, timeout=timeout,
            kwargs={"row_factory": dict_row}, open=True,
        )

    @contextlib.contextmanager
    def tenant(self, tenant_id: str | None) -> Iterator[None]:
        token = self._tenant_id.set(tenant_id or None)
        try:
            yield
        finally:
            self._tenant_id.reset(token)

    def _set_tenant(self, conn) -> None:
        # An unset tenant maps to NULL in the RLS policy and therefore returns no rows.
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (self._tenant_id.get() or "",))

    @contextlib.contextmanager
    def _connection(self):
        active = self._active_connection.get()
        if active is not None:
            self._set_tenant(active)
            yield active
            return
        with self._pool.connection() as conn:
            self._set_tenant(conn)
            yield conn

    @staticmethod
    def _adapt_sql(sql: str) -> str:
        # Repository SQL uses qmark placeholders and contains no literal question marks.
        return sql.replace("?", "%s")

    @contextlib.contextmanager
    def tx(self) -> Iterator["PostgresStore"]:
        active = self._active_connection.get()
        if active is not None:
            with active.transaction():
                self._set_tenant(active)
                yield self
            return
        with self._pool.connection() as conn:
            with conn.transaction():
                self._set_tenant(conn)
                token = self._active_connection.set(conn)
                try:
                    yield self
                finally:
                    self._active_connection.reset(token)

    def execute(self, sql: str, params: tuple | list = ()) -> int:
        with self._connection() as conn:
            return conn.execute(self._adapt_sql(sql), params).rowcount

    def query(self, sql: str, params: tuple | list = ()) -> list[dict]:
        with self._connection() as conn:
            return [dict(row) for row in conn.execute(self._adapt_sql(sql), params).fetchall()]

    def ping(self) -> bool:
        try:
            row = self.one("SELECT to_regclass('public.documents') IS NOT NULL AS ok")
            return bool(row and row["ok"])
        except Exception:
            return False

    def close(self) -> None:
        self._pool.close()
