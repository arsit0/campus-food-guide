from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.admin_management import Admin, Page, PageSize, ResourceId
from app.core.config import Settings, get_settings
from app.core.responses import success_response
from app.db.session import get_db
from app.schemas.admin_review import EmptyReview, NoteRejection, NoteStatus, RestaurantApproval, SubmissionRejection
from app.schemas.submissions import SubmissionStatus, SubmissionType
from app.services.admin_review_service import AdminReviewService
from app.services.storage_service import LocalStorageService

router=APIRouter(prefix='/api/admin',tags=['admin review'])


def service(session: Session=Depends(get_db),settings: Settings=Depends(get_settings)):
    return AdminReviewService(session,lambda:LocalStorageService(settings))


@router.get('/submissions')
def submissions(admin: Admin,type: SubmissionType,status: SubmissionStatus='pending',page: Page=1,
                page_size: PageSize=20,review=Depends(service)):
    return review.submissions(type,status,page,page_size)


@router.get('/submissions/restaurants/{submission_id}')
def restaurant(submission_id: ResourceId,admin: Admin,review=Depends(service)):
    return success_response(review.submission('restaurant',submission_id))


@router.get('/submissions/dishes/{submission_id}')
def dish(submission_id: ResourceId,admin: Admin,review=Depends(service)):
    return success_response(review.submission('dish',submission_id))


@router.post('/submissions/restaurants/{submission_id}/approve')
def approve_restaurant(submission_id: ResourceId,payload: RestaurantApproval,admin: Admin,review=Depends(service)):
    return success_response(review.approve_submission('restaurant',submission_id,payload,admin.user_id))


@router.post('/submissions/dishes/{submission_id}/approve')
def approve_dish(submission_id: ResourceId,payload: EmptyReview,admin: Admin,review=Depends(service)):
    return success_response(review.approve_submission('dish',submission_id,payload,admin.user_id))


@router.post('/submissions/restaurants/{submission_id}/reject')
def reject_restaurant(submission_id: ResourceId,payload: SubmissionRejection,admin: Admin,review=Depends(service)):
    return success_response(review.reject_submission('restaurant',submission_id,payload,admin.user_id))


@router.post('/submissions/dishes/{submission_id}/reject')
def reject_dish(submission_id: ResourceId,payload: SubmissionRejection,admin: Admin,review=Depends(service)):
    return success_response(review.reject_submission('dish',submission_id,payload,admin.user_id))


@router.get('/notes')
def notes(admin: Admin,status: NoteStatus='pending',page: Page=1,page_size: PageSize=20,review=Depends(service)):
    return review.notes(status,page,page_size)


@router.get('/notes/{note_id}')
def note(note_id: ResourceId,admin: Admin,review=Depends(service)):
    return success_response(review.note(note_id))


@router.post('/notes/{note_id}/approve')
def approve_note(note_id: ResourceId,payload: EmptyReview,admin: Admin,review=Depends(service)):
    return success_response(review.review_note(note_id,'approve',payload,admin.user_id))


@router.post('/notes/{note_id}/reject')
def reject_note(note_id: ResourceId,payload: NoteRejection,admin: Admin,review=Depends(service)):
    return success_response(review.review_note(note_id,'reject',payload,admin.user_id))


@router.post('/notes/{note_id}/offline')
def offline_note(note_id: ResourceId,payload: EmptyReview,admin: Admin,review=Depends(service)):
    return success_response(review.review_note(note_id,'offline',payload,admin.user_id))
