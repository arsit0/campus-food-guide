from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.admin_security import CurrentAdmin, get_current_admin
from app.core.config import Settings, get_settings
from app.core.responses import success_response
from app.db.session import get_db
from app.schemas.admin_management import DishPatch, RestaurantPatch, Status
from app.services.admin_management_service import AdminManagementService
from app.services.storage_service import LocalStorageService

router = APIRouter(prefix='/api/admin', tags=['admin management'])
Admin = Annotated[CurrentAdmin, Depends(get_current_admin, scope='function')]
Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
ResourceId = Annotated[int, Path(ge=1, le=18446744073709551615)]
RestaurantFilter = Annotated[int, Query(ge=1, le=18446744073709551615)]
CategoryFilter = Annotated[int, Query(ge=1, le=4294967295)]


def service(session: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    # Construct storage only when a new image actually needs a lease.
    return AdminManagementService(session, lambda: LocalStorageService(settings))


@router.get('/restaurants')
def restaurants(admin: Admin, status: Status | None = None, page: Page = 1, page_size: PageSize = 20,
                management=Depends(service)):
    return management.restaurants(status=status, page=page, page_size=page_size)


@router.get('/restaurants/{restaurant_id}')
def restaurant_detail(restaurant_id: ResourceId, admin: Admin, management=Depends(service)):
    return success_response(management.restaurant(restaurant_id))


@router.patch('/restaurants/{restaurant_id}')
def restaurant_patch(restaurant_id: ResourceId, payload: RestaurantPatch, admin: Admin, management=Depends(service)):
    return success_response(management.patch_restaurant(restaurant_id, payload, admin.user_id))


@router.get('/dishes')
def dishes(admin: Admin, status: Status | None = None, restaurant_id: RestaurantFilter | None = None,
           category_id: CategoryFilter | None = None, page: Page = 1, page_size: PageSize = 20,
           management=Depends(service)):
    return management.dishes(status=status, restaurant_id=restaurant_id, category_id=category_id,
                              page=page, page_size=page_size)


@router.get('/dishes/{dish_id}')
def dish_detail(dish_id: ResourceId, admin: Admin, management=Depends(service)):
    return success_response(management.dish(dish_id))


@router.patch('/dishes/{dish_id}')
def dish_patch(dish_id: ResourceId, payload: DishPatch, admin: Admin, management=Depends(service)):
    return success_response(management.patch_dish(dish_id, payload, admin.user_id))
