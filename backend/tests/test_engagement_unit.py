import pytest
from pydantic import ValidationError

from app.schemas.engagement import RatingRequest, EmptyFavoriteRequest


@pytest.mark.parametrize('score',[1,1.25,4.5,5,4.500,1.01])
def test_valid_score(score):
    assert float(RatingRequest(score=score).score) == score


@pytest.mark.parametrize('score',[.99,5.01,1.234,None,'4.5',True,False,float('nan'),float('inf'),float('-inf')])
def test_invalid_score(score):
    with pytest.raises(ValidationError):
        RatingRequest(score=score)


def test_forbid_identity():
    with pytest.raises(ValidationError):
        RatingRequest(score=4,user_id=123)
    with pytest.raises(ValidationError):
        EmptyFavoriteRequest(user_id=123)
