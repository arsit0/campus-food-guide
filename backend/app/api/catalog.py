from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.errors import APIError
from app.core.security import get_optional_current_user
from app.core.responses import paginated_response, success_response
from app.db.session import get_db
from app.repositories.catalog_repository import CatalogRepository
from app.services.catalog_service import dish, restaurant, require_item

router = APIRouter(prefix='/api', tags=['catalog'])
Positive = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


def repository(session: Session = Depends(get_db)):
    return CatalogRepository(session)


def personalized_repository(session: Session = Depends(get_db), user=Depends(get_optional_current_user)):
    return CatalogRepository(session, user.user_id if user is not None else None)


@router.get('/dishes')
def dishes(request: Request, channel: Literal['recommend', 'nearby', 'latest', 'cheap'] = 'recommend',
           category_id: Positive | None = None, page: Positive = 1, page_size: Size = 20,
           repo=Depends(personalized_repository)):
    if channel == 'recommend' and any(key in request.query_params for key in ('category_id', 'page', 'page_size')):
        raise APIError(status_code=400, code='VALIDATION_ERROR', message='推荐频道不接受分类或分页参数')
    rows, total = repo.dishes(channel=channel, category_id=category_id, page=page, page_size=page_size)
    items = [dish(row) for row in rows]
    if channel == 'recommend':
        return success_response({'items': items})
    return paginated_response(items, page=page, page_size=page_size, total=total)


@router.get('/dishes/{dish_id}')
def dish_detail(dish_id: int, repo=Depends(personalized_repository)):
    rows, _ = repo.dishes(dish_id=dish_id)
    return success_response(dish(require_item(rows)))


@router.get('/restaurants')
def restaurants(page: Positive = 1, page_size: Size = 20, repo=Depends(personalized_repository)):
    rows, total = repo.restaurants(page=page, page_size=page_size)
    return paginated_response([restaurant(row) for row in rows], page=page, page_size=page_size, total=total)


@router.get('/restaurants/{restaurant_id}')
def restaurant_detail(restaurant_id: int, repo=Depends(personalized_repository)):
    rows, _ = repo.restaurants(restaurant_id=restaurant_id)
    item = restaurant(require_item(rows))
    rows, _ = repo.dishes(restaurant_id=restaurant_id, channel='detail', all_items=True)
    return success_response({'restaurant': item, 'dishes': [dish(row) for row in rows]})


@router.get('/categories')
def categories(repo=Depends(repository)):
    return success_response({'items': [dict(row) for row in repo.categories()]})


@router.get('/search')
def search(q: str, page: Positive = 1, page_size: Size = 20, repo=Depends(personalized_repository)):
    keyword = q.strip()
    if not 1 <= len(keyword) <= 50:
        raise APIError(status_code=400, code='VALIDATION_ERROR', message='搜索词长度须为 1～50')
    ds, dt = repo.dishes(channel='search', keyword=keyword, page=page, page_size=page_size)
    rs, rt = repo.restaurants(keyword=keyword, page=page, page_size=page_size)
    return {'data': {'dishes': [dish(row) for row in ds], 'restaurants': [restaurant(row) for row in rs]},
            'meta': {'page': page, 'page_size': page_size, 'dish_total': dt,
                     'dish_total_pages': (dt + page_size - 1) // page_size,
                     'restaurant_total': rt, 'restaurant_total_pages': (rt + page_size - 1) // page_size}}
