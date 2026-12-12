from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.responses import success_response
from app.core.security import get_current_user, get_optional_current_user
from app.db.session import get_db
from app.schemas.engagement import EmptyFavoriteRequest
from app.schemas.notes import NoteRequest
from app.services.note_service import NoteService
from app.services.storage_service import LocalStorageService

router=APIRouter(prefix='/api',tags=['community notes'])
NoteId=Annotated[int,Path(ge=1,le=18446744073709551615)]
Page=Annotated[int,Query(ge=1)]
PageSize=Annotated[int,Query(ge=1,le=100)]
Empty=EmptyFavoriteRequest | None


def service(session: Session=Depends(get_db),user=Depends(get_current_user),settings: Settings=Depends(get_settings)):
    return NoteService(session,user.user_id,lambda:LocalStorageService(settings))


def public_service(session: Session=Depends(get_db),user=Depends(get_optional_current_user),settings: Settings=Depends(get_settings)):
    return NoteService(session,user.user_id if user is not None else None,lambda:LocalStorageService(settings))


@router.post('/notes')
def create_note(payload: NoteRequest,notes=Depends(service)):
    return success_response(notes.create(payload))


@router.get('/notes')
def discover(page: Page=1,page_size: PageSize=20,notes=Depends(public_service)):
    return notes.page('public',page,page_size)


@router.get('/me/notes')
def mine(page: Page=1,page_size: PageSize=20,notes=Depends(service)):
    return notes.page('mine',page,page_size)


@router.get('/notes/{note_id}')
def detail(note_id: NoteId,notes=Depends(public_service)):
    return success_response(notes.detail(note_id))


@router.delete('/notes/{note_id}')
def delete_note(note_id: NoteId,payload: Empty=Body(default=None),notes=Depends(service)):
    return success_response(notes.delete(note_id))


@router.post('/notes/{note_id}/like')
def like(note_id: NoteId,payload: Empty=Body(default=None),notes=Depends(service)):
    return success_response(notes.interact(note_id,'like',True))


@router.delete('/notes/{note_id}/like')
def unlike(note_id: NoteId,payload: Empty=Body(default=None),notes=Depends(service)):
    return success_response(notes.interact(note_id,'like',False))


@router.post('/notes/{note_id}/favorite')
def favorite(note_id: NoteId,payload: Empty=Body(default=None),notes=Depends(service)):
    return success_response(notes.interact(note_id,'favorite',True))


@router.delete('/notes/{note_id}/favorite')
def unfavorite(note_id: NoteId,payload: Empty=Body(default=None),notes=Depends(service)):
    return success_response(notes.interact(note_id,'favorite',False))
