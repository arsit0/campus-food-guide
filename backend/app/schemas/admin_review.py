from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

from app.schemas.admin_management import Latitude, Longitude, PatchRequest
from app.schemas.notes import NoteAuthor, NoteImage
from app.schemas.submissions import SubmissionJSON

NoteStatus = Literal['pending','approved','rejected','offline']
Reason = Annotated[StrictStr, Field(min_length=1,max_length=500)]


class EmptyReview(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RestaurantApproval(EmptyReview):
    latitude: Latitude
    longitude: Longitude
    location_note: Annotated[StrictStr,Field(max_length=500)] | None = None

    @field_validator('latitude','longitude',mode='before')
    @classmethod
    def json_number(cls,value):
        return PatchRequest.json_number(value)


class SubmissionRejection(EmptyReview):
    review_note: Reason

    @field_validator('review_note')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():
            raise ValueError('Reason must not be blank')
        return value


class NoteRejection(EmptyReview):
    review_comment: Reason

    @field_validator('review_comment')
    @classmethod
    def nonblank(cls,value):
        return SubmissionRejection.nonblank(value)


class AdminNote(SubmissionJSON):
    note_id: int
    user_id: int
    title: str
    content: str
    status: NoteStatus
    reviewer_id: int | None
    review_comment: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None
    author: NoteAuthor
    images: list[NoteImage]
