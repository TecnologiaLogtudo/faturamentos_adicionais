from __future__ import annotations

import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, declarative_base


DATABASE_URL = os.getenv("DATABASE_URL", "")

if not DATABASE_URL:
    # Default to a local SQLite database for dev/test convenience.
    DATABASE_URL = "sqlite:///./webapp.db"

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    future=True,
    connect_args=connect_args,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

Base = declarative_base()


def ensure_schema_updates(target_engine=engine) -> None:
    """Create missing tables and idempotently add new columns to existing databases."""
    Base.metadata.create_all(bind=target_engine)
    inspector = inspect(target_engine)
    if "job_runs" not in inspector.get_table_names():
        return

    existing_cols = {col["name"] for col in inspector.get_columns("job_runs")}
    dialect = target_engine.dialect.name
    json_type = "JSON" if dialect == "postgresql" else "TEXT"

    migrations = {
        "filename": "VARCHAR",
        "session_token": "VARCHAR",
        "uf": "VARCHAR",
        "executar_envios": "INTEGER DEFAULT 0",
        "current_phase": "VARCHAR DEFAULT 'F1'",
        "invalid_count": "INTEGER DEFAULT 0",
        "file_id": "VARCHAR",
        "mapping_json": json_type,
    }

    with target_engine.begin() as conn:
        for col_name, col_type in migrations.items():
            if col_name not in existing_cols:
                conn.execute(text(f"ALTER TABLE job_runs ADD COLUMN {col_name} {col_type}"))
