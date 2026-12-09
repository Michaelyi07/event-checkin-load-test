"""Check-in API stub (S3-MINI integration stub) — FastAPI + SQLAlchemy 2 + PostgreSQL 16.

Implements the ticket's check-in flow:
- POST /api/v1/checkin {ticket_code}: scan-to-check-in.
- Idempotent: a partial unique index on ticket_id (deleted_at IS NULL) makes
  duplicate scans collapse to a single row; the response returns the ORIGINAL
  record id with HTTP 200 and duplicate=true.
- Cancelled tickets are rejected with HTTP 409 {code: "cancelled_ticket"};
  no check-in record and no interaction record is written.
- A successful check-in writes exactly one interaction_record linked to the
  check-in record.

All business tables carry the unified column set:
id(UUID), org_id, site_id, created_at, created_by, updated_at, deleted_at.
Config is read exclusively from environment variables.
"""

from __future__ import annotations

import logging
import os
import sys
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    create_engine,
    delete,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DATABASE_URL = os.environ["CHECKIN_DATABASE_URL"]  # required, env-only per conventions

engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=40, max_overflow=20)


class Base(DeclarativeBase):
    pass


def _uuid_default() -> uuid.UUID:
    return uuid.uuid4()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=_uuid_default)
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), default=_uuid_default)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), default=_uuid_default)
    event_id: Mapped[str] = mapped_column(String(64))
    ticket_code: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="valid")  # valid | cancelled
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str] = mapped_column(String(64), default="load-test")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CheckInRecord(Base):
    __tablename__ = "check_in_records"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=_uuid_default)
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), default=_uuid_default)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), default=_uuid_default)
    event_id: Mapped[str] = mapped_column(String(64))
    ticket_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("tickets.id"))
    duplicate: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str] = mapped_column(String(64), default="load-test")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# Idempotency mechanism: at most one live check-in row per ticket.
Index(
    "uq_check_in_ticket_live",
    CheckInRecord.ticket_id,
    unique=True,
    postgresql_where=text("deleted_at IS NULL"),
)


class InteractionRecord(Base):
    __tablename__ = "interaction_records"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=_uuid_default)
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), default=_uuid_default)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), default=_uuid_default)
    check_in_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("check_in_records.id"))
    kind: Mapped[str] = mapped_column(String(32), default="check_in")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str] = mapped_column(String(64), default="load-test")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


app = FastAPI(title="check-in-api-stub")


class CheckInRequest(BaseModel):
    ticket_code: str


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.post("/api/v1/checkin")
def checkin(body: CheckInRequest) -> dict:
    with Session(engine) as session:
        ticket = session.execute(
            select(Ticket).where(Ticket.ticket_code == body.ticket_code, Ticket.deleted_at.is_(None))
        ).scalar_one_or_none()
        if ticket is None:
            raise HTTPException(status_code=404, detail={"code": "ticket_not_found"})
        if ticket.status == "cancelled":
            # Rejected: no check-in record, no interaction record.
            raise HTTPException(status_code=409, detail={"code": "cancelled_ticket"})

        # Idempotent insert: rely on the partial unique index; on conflict,
        # return the ORIGINAL record (duplicate=true), never a second row.
        record = CheckInRecord(event_id=ticket.event_id, ticket_id=ticket.id)
        session.add(record)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            original = session.execute(
                select(CheckInRecord)
                .where(
                    CheckInRecord.ticket_id == ticket.id,
                    CheckInRecord.deleted_at.is_(None),
                )
            ).scalar_one()
            return {
                "check_in_id": str(original.id),
                "ticket_id": str(ticket.id),
                "duplicate": True,
            }

        interaction = InteractionRecord(check_in_id=record.id)
        session.add(interaction)
        session.commit()
        return {
            "check_in_id": str(record.id),
            "ticket_id": str(ticket.id),
            "duplicate": False,
        }


@app.post("/api/v1/test/reset")
def test_reset() -> dict:
    """Test fixture endpoint: wipe and reseed (load-test runs only)."""
    with Session(engine) as session:
        session.execute(delete(InteractionRecord))
        session.execute(delete(CheckInRecord))
        session.execute(delete(Ticket))
        session.commit()
    return {"ok": True}


@app.post("/api/v1/test/seed")
def test_seed() -> dict:
    """Seed 285 fictional tickets (279 valid + 6 cancelled) for one event.

    The ticket scenario is 300 check-in SCANS of which 5% are duplicates and
    2% use cancelled tickets, so 285 distinct tickets receive first scans
    (279 valid + 6 cancelled) and 15 valid tickets get a second scan:
    279 + 15 + 6 = 300 scans."""
    import random

    rng = random.Random(2975)  # deterministic fixture
    event_id = "evt-2975-demo"
    tickets: list[Ticket] = []
    for i in range(285):
        tickets.append(
            Ticket(
                event_id=event_id,
                ticket_code=f"TKT-{i:04d}-{rng.randint(1000, 9999)}",
                status="cancelled" if i < 6 else "valid",
            )
        )
    cancelled_codes = [t.ticket_code for t in tickets if t.status == "cancelled"]
    valid_codes = [t.ticket_code for t in tickets if t.status == "valid"]
    with Session(engine) as session:
        session.add_all(tickets)
        session.commit()
    return {
        "event_id": event_id,
        "total": len(tickets),
        "cancelled": len(cancelled_codes),
        "cancelled_codes": cancelled_codes,
        "valid_codes": valid_codes,
    }
