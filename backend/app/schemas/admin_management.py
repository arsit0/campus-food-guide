from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, ClassVar, Literal

from pydantic import (BaseModel, ConfigDict, Field, StrictStr, field_serializer,
                      field_validator, model_validator)

Status = Literal['active', 'offline']
Id64 = Annotated[int, Field(strict=True, ge=1, le=18446744073709551615)]
Id32 = Annotated[int, Field(strict=True, ge=1, le=4294967295)]
Name = Annotated[StrictStr, Field(min_length=1, max_length=100)]
ImagePath = Annotated[StrictStr, Field(max_length=500)]
Latitude = Annotated[Decimal, Field(ge=-90, le=90, max_digits=10, decimal_places=7)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180, max_digits=10, decimal_places=7)]
Accuracy = Annotated[Decimal, Field(ge=0, max_digits=8, decimal_places=2)]
Price = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Score = Annotated[Decimal, Field(ge=1, le=5, max_digits=3, decimal_places=2)]


class PatchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    required_if_present: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode='after')
    def nonempty_and_nonnullable(self):
        if not self.model_fields_set:
            raise ValueError('At least one change is required')
        for key in self.required_if_present & self.model_fields_set:
            value = getattr(self, key)
            if value is None or (isinstance(value, str) and not value.strip()):
                raise ValueError('Required fields cannot be null or blank')
        return self

    @field_validator('latitude', 'longitude', 'location_accuracy_m', 'price', 'initial_score',
                     mode='before', check_fields=False)
    @classmethod
    def json_number(cls, value):
        if value is None:
            return None
        if type(value) not in (int, float, Decimal):
            raise ValueError('Expected a JSON number')
        number = Decimal(str(value))
        if not number.is_finite():
            raise ValueError('Expected a finite number')
        return number

    @field_validator('description', check_fields=False)
    @classmethod
    def text_capacity(cls, value):
        if value is not None and len(value.encode('utf-8')) > 65535:
            raise ValueError('Description exceeds the existing TEXT column capacity')
        return value


class RestaurantPatch(PatchRequest):
    required_if_present = frozenset({'name', 'address', 'latitude', 'longitude', 'status'})
    name: Name | None = None
    address: Annotated[StrictStr, Field(min_length=1, max_length=255)] | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    location_source: Annotated[StrictStr, Field(max_length=50)] | None = None
    location_accuracy_m: Accuracy | None = None
    location_note: Annotated[StrictStr, Field(max_length=500)] | None = None
    description: StrictStr | None = None
    cover_image_path: ImagePath | None = None
    status: Status | None = None

    @model_validator(mode='after')
    def coordinate_pair(self):
        if ('latitude' in self.model_fields_set) != ('longitude' in self.model_fields_set):
            raise ValueError('Latitude and longitude must be submitted together')
        return self


class DishPatch(PatchRequest):
    required_if_present = frozenset({'restaurant_id', 'category_id', 'dish_name', 'status'})
    restaurant_id: Id64 | None = None
    category_id: Id32 | None = None
    dish_name: Name | None = None
    description: StrictStr | None = None
    price: Price | None = None
    image_path: ImagePath | None = None
    initial_score: Score | None = None
    status: Status | None = None


class AdminResource(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    import_code: str | None
    status: Status
    created_by: int | None
    updated_by: int | None
    created_at: datetime
    updated_at: datetime

    @field_serializer('*', when_used='json')
    def json_values(self, value):
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, datetime):
            utc = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
            return utc.isoformat().replace('+00:00', 'Z')
        return value


class AdminRestaurant(AdminResource):
    restaurant_id: int
    name: str
    address: str
    latitude: Decimal
    longitude: Decimal
    location_source: str | None
    location_accuracy_m: Decimal | None
    location_note: str | None
    description: str | None
    cover_image_path: str | None


class AdminDish(AdminResource):
    dish_id: int
    restaurant_id: int
    category_id: int
    dish_name: str
    description: str | None
    price: Decimal | None
    image_path: str | None
    initial_score: Decimal | None
