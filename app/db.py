from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session

from .settings import DATABASE_URL


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class SessionRow(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    student_name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(120))
    active_agent: Mapped[str] = mapped_column(String(40), default="context")
    pending_return_agent: Mapped[str | None] = mapped_column(String(40), nullable=True)
    knowledge_turns_used: Mapped[int] = mapped_column(Integer, default=0)
    knowledge_turn_limit: Mapped[int] = mapped_column(Integer, default=10)
    callback_count: Mapped[int] = mapped_column(Integer, default=0)
    role_exchange_count: Mapped[int] = mapped_column(Integer, default=0)
    draft: Mapped[str] = mapped_column(Text, default="")
    draft_revisions_json: Mapped[str] = mapped_column(Text, default="[]")
    report_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class MessageRow(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    agent: Mapped[str] = mapped_column(String(40))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EventRow(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def _engine_url(url: str) -> str:
    # Render sometimes gives postgres://; SQLAlchemy 2 wants postgresql+psycopg://
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


engine = create_engine(_engine_url(DATABASE_URL), future=True)


def init_db() -> None:
    Base.metadata.create_all(engine)


def session_scope() -> Session:
    return Session(engine, expire_on_commit=False)


def session_to_dict(row: SessionRow, messages: list[MessageRow] | None = None) -> dict[str, Any]:
    revisions = json.loads(row.draft_revisions_json or "[]")
    report = json.loads(row.report_json) if row.report_json else None
    out: dict[str, Any] = {
        "id": row.id,
        "student_name": row.student_name,
        "country": row.country,
        "active_agent": row.active_agent,
        "pending_return_agent": row.pending_return_agent,
        "knowledge_turns_used": row.knowledge_turns_used,
        "knowledge_turn_limit": row.knowledge_turn_limit,
        "knowledge_turns_remaining": max(0, row.knowledge_turn_limit - row.knowledge_turns_used),
        "callback_count": row.callback_count,
        "role_exchange_count": row.role_exchange_count,
        "draft": row.draft,
        "draft_revisions": revisions,
        "report": report,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if messages is not None:
        out["messages"] = [
            {
                "id": m.id,
                "agent": m.agent,
                "role": m.role,
                "content": m.content,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ]
    return out


def get_session(db: Session, session_id: str) -> SessionRow | None:
    return db.get(SessionRow, session_id)


def list_messages(db: Session, session_id: str) -> list[MessageRow]:
    return list(db.scalars(select(MessageRow).where(MessageRow.session_id == session_id).order_by(MessageRow.id)))


def add_message(db: Session, session_id: str, agent: str, role: str, content: str) -> MessageRow:
    row = MessageRow(session_id=session_id, agent=agent, role=role, content=content)
    db.add(row)
    return row


def add_event(db: Session, session_id: str, kind: str, detail: str = "") -> EventRow:
    row = EventRow(session_id=session_id, kind=kind, detail=detail)
    db.add(row)
    return row


def list_events(db: Session, session_id: str) -> list[EventRow]:
    return list(db.scalars(select(EventRow).where(EventRow.session_id == session_id).order_by(EventRow.id)))
