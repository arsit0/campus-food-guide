from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_serializer, field_validator

from app.schemas.admin_management import Id32, Id64, ImagePath, Name, Price

SubmissionType = Literal['restaurant','dish']
SubmissionStatus = Literal['pending','approved','rejected']


class SubmissionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    description: StrictStr | None = None

    @field_validator('name','address','dish_name',check_fields=False)
    @classmethod
    def nonblank(cls,value):
        if not value.strip():
            raise ValueError('Required text must not be blank')
        return value

    @field_validator('description')
    @classmethod
    def text_capacity(cls,value):
        if value is not None and len(value.encode('utf-8')) > 65535:
            raise ValueError('Description exceeds TEXT capacity')
        return value


class RestaurantSubmissionRequest(SubmissionRequest):
    name: Name
    address: Annotated[StrictStr,Field(min_length=1,max_length=255)]
    cover_image_path: ImagePath | None = None


class DishSubmissionRequest(SubmissionRequest):
    restaurant_id: Id64
    category_id: Id32
    dish_name: Name
    price: Price | None = None
    image_path: ImagePath | None = None

    @field_validator('price',mode='before')
    @classmethod
    def json_number(cls,value):
        if value is None:
            return None
        if type(value) not in (int,float,Decimal):
            raise ValueError('Price must be a JSON number')
        number=Decimal(str(value))
        if not number.is_finite():
            raise ValueError('Price must be finite')
        return number


class SubmissionJSON(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @field_serializer('*',when_used='json')
    def json_values(self,value):
        if isinstance(value,Decimal):
            return float(value)
        if isinstance(value,datetime):
            utc=value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
            return utc.isoformat().replace('+00:00','Z')
        return value


class SubmissionCreated(SubmissionJSON):
    submission_id: int
    status: Literal['pending']
    created_at: datetime


class SubmissionRecord(SubmissionJSON):
    submission_id: int
    user_id: int
    status: SubmissionStatus
    reviewer_id: int | None
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RestaurantSubmission(SubmissionRecord):
    name: str
    address: str
    latitude: Decimal | None
    longitude: Decimal | None
    location_source: str | None
    location_accuracy_m: Decimal | None
    location_note: str | None
    description: str | None
    cover_image_path: str | None
    approved_restaurant_id: int | None


class DishSubmission(SubmissionRecord):
    restaurant_id: int
    category_id: int
    dish_name: str
    description: str | None
    price: Decimal | None
    image_path: str | None
    approved_dish_id: int | None
