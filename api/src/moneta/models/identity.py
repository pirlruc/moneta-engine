"""Users, sessions, and the audit log. Revision 0001."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, timestamp_now, uuid_pk


class AppUser(Base):
    """A person who can sign in. There is no public registration."""

    __tablename__ = "app_user"
    __table_args__ = (CheckConstraint("locale in ('pt-PT', 'en')", name="locale"),)

    id: Mapped[UUID] = uuid_pk()
    username: Mapped[str] = mapped_column(CITEXT, unique=True)
    display_name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    locale: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pt-PT'"))
    created_at: Mapped[datetime] = timestamp_now()
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Session(Base):
    """A server session. The raw token is never stored."""

    __tablename__ = "session"
    __table_args__ = (
        Index("ix_session_user_id", "user_id"),
        Index("ix_session_expires_at", "expires_at"),
    )

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app_user.id"))
    csrf_hash: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = timestamp_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    user_agent_hash: Mapped[bytes | None] = mapped_column(LargeBinary)


class AuditLog(Base):
    """One recorded change. The diff must not contain secrets or file bytes."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_entity_entity_id", "entity", "entity_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    at: Mapped[datetime] = timestamp_now()
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("app_user.id"))
    entity: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    diff: Mapped[dict[str, object]] = mapped_column(JSONB)
