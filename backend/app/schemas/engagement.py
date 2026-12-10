from decimal import Decimal

from pydantic import BaseModel, ConfigDict, field_validator


class RatingRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    score: Decimal

    @field_validator('score', mode='before')
    @classmethod
    def numeric_score(cls, value):
        if type(value) not in (int, float, Decimal):
            raise ValueError('score must be a JSON number')
        score = Decimal(str(value))
        if not score.is_finite() or not 1 <= score <= 5 or score * 100 != (score * 100).to_integral_value():
            raise ValueError('score must be between 1 and 5 with at most two decimal places')
        return score


class EmptyFavoriteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
