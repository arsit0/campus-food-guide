from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.admin_security import CurrentAdmin, get_current_admin
from app.core.responses import success_response
from app.db.session import get_db
from app.schemas.admin_auth import AdminLoginRequest
from app.services.admin_auth_service import AdminAuthService

router = APIRouter(prefix='/api/admin', tags=['admin auth'])


@router.post('/auth/login')
def login(payload: AdminLoginRequest, session: Session = Depends(get_db)):
    return success_response(AdminAuthService(session).login(payload))


@router.get('/me')
def me(admin: CurrentAdmin = Depends(get_current_admin, scope='function')):
    return success_response(admin.public_data())


@router.post('/auth/logout')
def logout(admin: CurrentAdmin = Depends(get_current_admin, scope='function'), session: Session = Depends(get_db)):
    AdminAuthService(session).logout(admin)
    return success_response({'logged_out':True})
