"""Shared DB access for check scripts (SQLAlchemy 2, PostgreSQL via env)."""

from __future__ import annotations

import os

from sqlalchemy import create_engine, text

DATABASE_URL = os.environ["CHECKIN_DATABASE_URL"]  # required, env-only per conventions

engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def fetchall(sql: str, params: dict | None = None) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params or {})
        return [dict(r._mapping) for r in rows]


def fetchone(sql: str, params: dict | None = None) -> dict | None:
    rows = fetchall(sql, params)
    return rows[0] if rows else None


def load_plan(path: str) -> dict:
    import json

    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
