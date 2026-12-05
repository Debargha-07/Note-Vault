from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

class NoteBase(BaseModel):
    title: str = Field(max_length=200, min_length=1)
    content: str = ""
    is_pinned: bool = False


#Client JSON---> FastAPI ---> Dictionary
class NoteCreate(NoteBase):
    pass

#Client JSON---> FastAPI ---> Dictionary
class NoteUpdate(BaseModel):
    title: str | None= Field(default=None, max_length=200, min_length=1)
    content: str | None=None
    is_pinned: bool | None=None


#DB ---> SQL Alchemy Object --[Convert this to a Dict object] -> ConfigDict ---> Dictionary
class NoteRead(NoteBase):

    model_config= ConfigDict(from_attributes=True)

    id: int 
    user_id: int
    created_at: datetime
    updated_at: datetime


#Same as NoteRead, plus when the note was trashed. Used only by GET /notes/trash.
class NoteTrashRead(NoteRead):
    deleted_at: datetime