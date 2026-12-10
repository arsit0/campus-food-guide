from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictStr, field_validator


class WechatLoginRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: StrictStr

    @field_validator('code')
    @classmethod
    def nonempty_code(cls, value):
        if not value.strip():
            raise ValueError('code must not be blank')
        return value


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    nickname: str | None
    avatar_url: str | None
    role: Literal['user']


class CurrentUser(UserSummary):
    created_at: datetime


class LoginResponse(BaseModel):
    access_token: str
    token_type: Literal['Bearer'] = 'Bearer'
    expires_in: int
    expires_at: datetime
    user: UserSummary
