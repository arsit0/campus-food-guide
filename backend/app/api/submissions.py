from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.responses import success_response
from app.core.security import get_current_user
from app.db.session import get_db
from app.schemas.submissions import DishSubmissionRequest, RestaurantSubmissionRequest, SubmissionType
from app.services.storage_service import LocalStorageService
from app.services.submission_service import SubmissionService

router=APIRouter(prefix='/api',tags=['user submissions'])


def service(session: Session=Depends(get_db),user=Depends(get_current_user),settings: Settings=Depends(get_settings)):
    return SubmissionService(session,user.user_id,lambda:LocalStorageService(settings))


@router.post('/submissions/restaurants')
def restaurant_submission(payload: RestaurantSubmissionRequest,submissions=Depends(service)):
    return success_response(submissions.create('restaurant',payload))


@router.post('/submissions/dishes')
def dish_submission(payload: DishSubmissionRequest,submissions=Depends(service)):
    return success_response(submissions.create('dish',payload))


@router.get('/me/submissions')
def my_submissions(type: SubmissionType | None=None,page: Annotated[int,Query(ge=1)]=1,
                   page_size: Annotated[int,Query(ge=1,le=100)]=20,submissions=Depends(service)):
    return submissions.mine(type,page,page_size)
