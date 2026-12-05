from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Note, User
from app.schemas import NoteCreate, NoteUpdate

# ---------------------------------------------------------------------------
# Shared building blocks.
# Every "is this note active?" / "is this note in the trash?" decision is made
# here, ONCE. If a new read path is added later, it should reuse these instead
# of re-typing `deleted_at IS NULL`, which is how deleted notes leak.
# ---------------------------------------------------------------------------
ACTIVE = Note.deleted_at.is_(None)
TRASHED = Note.deleted_at.is_not(None)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")


#C
def create_note(db: Session, user: User, payload: NoteCreate) -> Note:
    note = Note(**payload.model_dump(), user_id=user.id)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


#R
def _get_owned_note_any_state(db: Session, user: User, note_id: int) -> Note:
    """Find one of the user's notes whether it is active OR in the trash.

    Ownership is always enforced here (404 for missing and for someone else's
    note, so we never reveal that another user's note exists). Only restore and
    permanent delete need to see trashed notes, so only they call this directly.
    """
    note = db.get(Note, note_id)
    if note is None or note.user_id != user.id:
        raise _not_found()
    return note


def get_owned_note(db: Session, user: User, note_id: int) -> Note:
    """Normal 'get my note': a trashed note counts as not found."""
    note = _get_owned_note_any_state(db, user, note_id)
    if note.deleted_at is not None:
        raise _not_found()
    return note


def list_notes(db: Session, user: User) -> list[Note]:
    stmt = (
        select(Note)
        .where(Note.user_id == user.id, ACTIVE)
        .order_by(Note.is_pinned.desc(), Note.updated_at.desc())
    )
    return list(db.scalars(stmt))


def list_trash(db: Session, user: User) -> list[Note]:
    # Newest deletion first. id DESC only breaks exact timestamp ties.
    stmt = (
        select(Note)
        .where(Note.user_id == user.id, TRASHED)
        .order_by(Note.deleted_at.desc(), Note.id.desc())
    )
    return list(db.scalars(stmt))


#U
def update_note(db: Session, user: User, note_id: int, payload: NoteUpdate) -> Note:
    note = get_owned_note(db, user, note_id)  # active only -> 404 if trashed
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(note, field, value)

    db.commit()
    db.refresh(note)
    return note


#D  (soft delete: move to trash, keep the row)
def delete_note(db: Session, user: User, note_id: int) -> None:
    note = get_owned_note(db, user, note_id)  # already trashed -> 404
    note.deleted_at = _utcnow()
    db.commit()


#Restore
def restore_note(db: Session, user: User, note_id: int) -> Note:
    note = _get_owned_note_any_state(db, user, note_id)
    if note.deleted_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Note is not in the trash"
        )
    note.deleted_at = None
    db.commit()
    db.refresh(note)
    return note


#Permanent delete (one note)
def permanent_delete_note(db: Session, user: User, note_id: int) -> None:
    note = _get_owned_note_any_state(db, user, note_id)
    if note.deleted_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Note must be in the trash before it can be permanently deleted",
        )
    db.delete(note)
    db.commit()


#Empty trash (all of the current user's trashed notes; active notes untouched). 
# note_tags rows go away through the table's ON DELETE CASCADE foreign key.
def empty_trash(db: Session, user: User) -> None:
    db.execute(
        delete(Note).where(Note.user_id == user.id, TRASHED),
        execution_options={"synchronize_session": False},
    )
    db.commit()

