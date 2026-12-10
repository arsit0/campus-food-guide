import re

from pydantic import BaseModel, ConfigDict, SecretStr, StrictStr, field_validator

USERNAME_PATTERN = r'^[a-z0-9][a-z0-9._-]{2,31}$'


class AdminLoginRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: StrictStr
    password: SecretStr

    @field_validator('username')
    @classmethod
    def valid_username(cls, value):
        # Compatibility interpretation confirmed by the project owner: Migration 004's full regex.
        if re.fullmatch(USERNAME_PATTERN, value) is None:
            raise ValueError('Invalid username format')
        return value

    @field_validator('password', mode='before')
    @classmethod
    def valid_password(cls, value):
        if type(value) is not str or not 12 <= len(value) <= 128:
            raise ValueError('Password must contain 12 to 128 characters')
        return value
