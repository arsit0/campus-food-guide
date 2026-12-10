from datetime import timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.responses import success_response
from app.core.security import TOKEN_LIFETIME, get_current_user, issue_token, jwt_key
from app.db.session import get_db
from app.schemas.auth import CurrentUser, LoginResponse, UserSummary, WechatLoginRequest
from app.services.auth_service import exchange_code, find_or_create_user, wechat_client

router = APIRouter(prefix='/api', tags=['user auth'])


@router.post('/auth/wechat')
def login(payload: WechatLoginRequest, session: Session = Depends(get_db),
          settings: Settings = Depends(get_settings), client=Depends(wechat_client)):
    jwt_key(settings)  # Fail closed before performing an exchange or creating a user.
    openid = exchange_code(payload.code, settings, client)
    user = find_or_create_user(session, openid)
    token, expiry = issue_token(user.user_id, settings)
    data = LoginResponse(access_token=token, expires_in=TOKEN_LIFETIME,
                         expires_at=expiry, user=UserSummary.model_validate(user))
    return success_response(data.model_dump(mode='json'))


@router.get('/me')
def me(user=Depends(get_current_user)):
    data = CurrentUser.model_validate(user)
    data.created_at = data.created_at.replace(tzinfo=timezone.utc)
    return success_response(data.model_dump(mode='json'))
