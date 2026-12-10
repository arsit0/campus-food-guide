from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.core.responses import success_response
from app.core.security import get_current_user
from app.db.session import get_db
from app.schemas.engagement import RatingRequest, EmptyFavoriteRequest
from app.services.engagement_service import EngagementService

router = APIRouter(prefix='/api', tags=['rating and favorites'])


def service(session: Session = Depends(get_db), user=Depends(get_current_user)):
    return EngagementService(session,user.user_id)


@router.post('/dishes/{dish_id}/rating')
def rate(dish_id: int, payload: RatingRequest, engagement=Depends(service)):
    return success_response(engagement.rate(dish_id,payload.score))


@router.post('/restaurants/{restaurant_id}/favorite')
def favorite_restaurant(restaurant_id: int, payload: EmptyFavoriteRequest | None = Body(default=None), engagement=Depends(service)):
    return success_response(engagement.favorite('restaurant',restaurant_id,True))


@router.delete('/restaurants/{restaurant_id}/favorite')
def unfavorite_restaurant(restaurant_id: int, payload: EmptyFavoriteRequest | None = Body(default=None), engagement=Depends(service)):
    return success_response(engagement.favorite('restaurant',restaurant_id,False))


@router.post('/dishes/{dish_id}/favorite')
def favorite_dish(dish_id: int, payload: EmptyFavoriteRequest | None = Body(default=None), engagement=Depends(service)):
    return success_response(engagement.favorite('dish',dish_id,True))


@router.delete('/dishes/{dish_id}/favorite')
def unfavorite_dish(dish_id: int, payload: EmptyFavoriteRequest | None = Body(default=None), engagement=Depends(service)):
    return success_response(engagement.favorite('dish',dish_id,False))


@router.get('/me/favorites')
def favorites(type: Literal['restaurant','dish','note'], page: Annotated[int,Query(ge=1)] = 1,
              page_size: Annotated[int,Query(ge=1,le=100)] = 20, engagement=Depends(service)):
    return engagement.favorites(type,page,page_size)
