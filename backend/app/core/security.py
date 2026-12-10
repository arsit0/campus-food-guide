"""Ordinary-user JWT and database-backed identity dependency."""
from datetime import datetime, timezone
import re

from fastapi import Depends, Request
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import APIError
from app.db.models import get_user_model
from app.db.session import get_db

ISSUER = 'zhongshen-food-api'
TOKEN_LIFETIME = 604800


def auth_error(code: str, status=401):
    messages = {'AUTH_REQUIRED': '需要登录', 'AUTH_INVALID': '登录凭据无效',
                'AUTH_EXPIRED': '会话已过期', 'FORBIDDEN': '无权执行此操作',
                'ACCOUNT_DISABLED': '账号已禁用', 'INTERNAL_ERROR': '服务器内部错误'}
    return APIError(status_code=status, code=code, message=messages[code])


def jwt_key(settings: Settings) -> str:
    key = settings.user_jwt_secret.get_secret_value()
    if len(key.encode('utf-8')) < 32:
        raise auth_error('INTERNAL_ERROR', 500)
    return key


def issue_token(user_id: int, settings: Settings):
    now = int(datetime.now(timezone.utc).timestamp())
    expiry = now + TOKEN_LIFETIME
    token = jwt.encode({'sub': str(user_id), 'role': 'user', 'iat': now,
                        'exp': expiry, 'iss': ISSUER}, jwt_key(settings), algorithm='HS256')
    return token, datetime.fromtimestamp(expiry, timezone.utc)


def decode_token(token: str, settings: Settings) -> dict:
    key = jwt_key(settings)
    try:
        claims = jwt.decode(token, key, algorithms=['HS256'], issuer=ISSUER,
                            options={'require': ['sub', 'role', 'iat', 'exp', 'iss'],
                                     'verify_exp': False})
    except jwt.ExpiredSignatureError:
        raise auth_error('AUTH_EXPIRED') from None
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        raise auth_error('AUTH_INVALID') from None
    subject = claims['sub']
    if (not isinstance(subject, str) or not re.fullmatch(r'[1-9][0-9]{0,19}', subject)
            or int(subject) > 18446744073709551615
            or type(claims['iat']) is not int or type(claims['exp']) is not int
            or claims['exp'] - claims['iat'] != TOKEN_LIFETIME):
        raise auth_error('AUTH_INVALID')
    # Validate claim types before expiration: a boolean exp is malformed, not expired.
    try:
        jwt.decode(token, key, algorithms=['HS256'], issuer=ISSUER)
    except jwt.ExpiredSignatureError:
        raise auth_error('AUTH_EXPIRED') from None
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        raise auth_error('AUTH_INVALID') from None
    if claims['role'] != 'user':
        raise auth_error('FORBIDDEN', 403)
    return claims


def check_user(user):
    if user is None:
        raise auth_error('AUTH_INVALID')
    if user.status != 'active':
        raise auth_error('ACCOUNT_DISABLED', 403)
    if user.role != 'user':
        raise auth_error('FORBIDDEN', 403)
    return user


def get_current_user(request: Request, session: Session = Depends(get_db),
                     settings: Settings = Depends(get_settings)):
    header = request.headers.get('authorization')
    if header is None:
        raise auth_error('AUTH_REQUIRED')
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != 'bearer':
        raise auth_error('AUTH_INVALID')
    if parts[1].startswith('adm_'):
        raise auth_error('FORBIDDEN', 403)
    claims = decode_token(parts[1], settings)
    model = get_user_model(session.get_bind().engine)
    # populate_existing also prevents a long-lived Session identity map from hiding state changes.
    user = session.scalar(select(model).where(model.user_id == int(claims['sub']))
                          .execution_options(populate_existing=True))
    return check_user(user)


def get_optional_current_user(request: Request, session: Session = Depends(get_db),
                              settings: Settings = Depends(get_settings)):
    if request.headers.get('authorization') is None:
        return None
    return get_current_user(request, session, settings)
