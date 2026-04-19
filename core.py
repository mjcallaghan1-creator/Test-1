"""Database session factory.

Centralizes how the app connects to Postgres. Anything that needs to
read or write data imports `SessionLocal` from here.
"""

from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _database_url() -> str:
    """Resolve the database URL from environment, falling back to local dev."""
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://exact:exact@localhost:5432/exact_am",
    )


engine = create_engine(
    _database_url(),
    pool_pre_ping=True,  # verify connections before handing them out
    echo=False,  # set True for SQL-level debugging
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)
