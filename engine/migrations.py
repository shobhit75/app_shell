"""Explicit, serialized PostgreSQL migration runner."""
from __future__ import annotations

from pathlib import Path

_LOCK_ID = 741928506311


def apply_migrations(database_url: str, directory: Path | None = None) -> list[str]:
    if not database_url.startswith(("postgres://", "postgresql://")):
        raise RuntimeError("A privileged PostgreSQL migration URL is required")
    import psycopg

    migration_dir = directory or Path(__file__).resolve().parent.parent / "migrations" / "pg"
    files = sorted(migration_dir.glob("[0-9][0-9][0-9]_*.sql"))
    if not files:
        raise RuntimeError(f"No PostgreSQL migrations found in {migration_dir}")
    applied: list[str] = []
    with psycopg.connect(database_url, connect_timeout=10) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_ID,))
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at text NOT NULL)")
            for path in files:
                version = path.name
                if conn.execute("SELECT 1 FROM schema_migrations WHERE version=%s", (version,)).fetchone():
                    continue
                with conn.transaction():
                    conn.execute(path.read_text(encoding="utf-8"), prepare=False)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, applied_at) VALUES (%s, now()::text)",
                        (version,),
                    )
                applied.append(version)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_ID,))
    return applied
