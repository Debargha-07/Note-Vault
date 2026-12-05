from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.note_tags import note_tags


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default="")#default ="" means you can have a blank note but it should have a title
    is_pinned: Mapped[bool] = mapped_column(default=False)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        onupdate=func.now()
    )

    # Soft delete: NULL = active note, a timestamp = note is in the trash.
    # No default on purpose, so every existing/new note starts out active.
    # MySQL DATETIME has no fractional seconds by default, so two deletes in
    # the same second would tie when sorting the trash -> use DATETIME(6) on MySQL.
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"),
        nullable=True,
        index=True,
    )

    user: Mapped["User"] = relationship(back_populates="notes")
    tags: Mapped[list["Tag"]] = relationship(
        secondary=note_tags,
        back_populates="notes"
    )

    def __repr__(self) -> str:
        return f"<Note id={self.id} title={self.title!r} user_id={self.user_id}>"