from datetime import datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StrictStr, field_validator

from app.schemas.admin_management import ImagePath
from app.schemas.submissions import SubmissionJSON


class NoteRequest(SubmissionJSON):
    model_config=ConfigDict(extra='forbid')
    title: Annotated[StrictStr,Field(min_length=1,max_length=255)]
    content: StrictStr
    image_paths: Annotated[list[ImagePath],Field(strict=True,max_length=9)]=Field(default_factory=list)

    @field_validator('title','content')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():
            raise ValueError('Title and content must not be blank')
        encoded=value.encode('utf-8')
        if len(encoded)>65535:
            raise ValueError('Content exceeds TEXT capacity')
        return value

    @field_validator('image_paths')
    @classmethod
    def distinct(cls,value):
        if len(set(value))!=len(value):
            raise ValueError('Duplicate image paths')
        return value


class NoteCreated(SubmissionJSON):
    note_id: int
    status: Literal['pending']
    created_at: datetime


class NoteAuthor(SubmissionJSON):
    user_id: int
    nickname: str | None
    avatar_url: str | None


class NoteImage(SubmissionJSON):
    image_id: int
    image_path: str
    sort_order: int


class CommunityNote(SubmissionJSON):
    note_id: int
    title: str
    content: str
    created_at: datetime
    author: NoteAuthor
    images: list[NoteImage]
    like_count: int
    is_liked: bool
    is_favorited: bool


class OwnNote(CommunityNote):
    status: Literal['pending','approved','rejected','offline']
    review_comment: str | None
    reviewed_at: datetime | None
    deleted_at: datetime | None
