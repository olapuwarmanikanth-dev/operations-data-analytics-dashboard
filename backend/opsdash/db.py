from __future__ import annotations

from pathlib import Path

import psycopg

from opsdash.config import BACKEND_DIR

MIGRATIONS_DIR = BACKEND_DIR / "sql" / "migrations"


def to_psycopg_url(url: str) -> str:
    """Accept SQLAlchemy-style URLs (postgresql+psycopg://) as well as plain libpq URLs."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def connect(url: str, *, autocommit: bool = False) -> psycopg.Connection:
    if not url:
        raise RuntimeError("DATABASE_URL is not set (see .env.example)")
    # Sessions run in UTC so timestamps and ::date casts never depend on the server's local zone.
    return psycopg.connect(to_psycopg_url(url), autocommit=autocommit, options="-c TimeZone=UTC")


def migrate(conn: psycopg.Connection) -> list[str]:
    """Apply sql/migrations/*.sql in name order, once each. Returns the files applied now."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS public.schema_migrations "
        "(filename text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = {row[0] for row in conn.execute("SELECT filename FROM public.schema_migrations")}
    applied: list[str] = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in done:
            continue
        conn.execute(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO public.schema_migrations (filename) VALUES (%s)", (path.name,))
        applied.append(path.name)
    # Grants are not a one-off migration: re-applying them reaches a reader role created later.
    conn.execute(read_sql("grants.sql"))
    conn.commit()
    return applied


def read_sql(name: str) -> str:
    return (BACKEND_DIR / "sql" / name).read_text(encoding="utf-8")


def sql_path(name: str) -> Path:
    return BACKEND_DIR / "sql" / name
