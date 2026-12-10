import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.security import auth_error, check_user
from app.db.models import get_user_model

WECHAT_URL = 'https://api.weixin.qq.com/sns/jscode2session'
MOCK_IDENTITIES = {'dev-user-1': 'dev-openid-user-1', 'dev-user-2': 'dev-openid-user-2'}


def wechat_client():
    # No retries for one-use codes; redirects must not forward credential query strings.
    with httpx.Client(timeout=5.0, follow_redirects=False) as client:
        yield client


def exchange_code(code, settings, client):
    if settings.wechat_mock_login_enabled:
        if settings.environment != 'development':
            raise auth_error('INTERNAL_ERROR', 500)
        if code not in MOCK_IDENTITIES:
            raise auth_error('AUTH_INVALID')
        return MOCK_IDENTITIES[code]
    secret = settings.wechat_app_secret.get_secret_value()
    if not settings.wechat_app_id or not secret:
        raise auth_error('INTERNAL_ERROR', 500)
    try:
        response = client.get(WECHAT_URL, params={'appid': settings.wechat_app_id,
                              'secret': secret, 'js_code': code, 'grant_type': 'authorization_code'},
                              timeout=5.0)
        if response.status_code != 200:
            raise auth_error('INTERNAL_ERROR', 500)
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise auth_error('INTERNAL_ERROR', 500) from None
    if not isinstance(data, dict):
        raise auth_error('INTERNAL_ERROR', 500)
    error = data.get('errcode', 0)
    if type(error) is not int:
        raise auth_error('INTERNAL_ERROR', 500)
    if error in (40029, 40163):
        raise auth_error('AUTH_INVALID')
    openid = data.get('openid')
    if error or not isinstance(openid, str) or not openid.strip() or len(openid) > 128:
        raise auth_error('INTERNAL_ERROR', 500)
    return openid


def find_or_create_user(session, openid):
    model = get_user_model(session.get_bind().engine)
    query = select(model).where(model.openid == openid)
    user = session.scalar(query)
    if user is not None:
        return check_user(user)
    user = model(openid=openid, role='user', status='active')
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        # Only recover from MySQL duplicate-key races; never swallow other integrity errors.
        if not error.orig.args or error.orig.args[0] != 1062:
            raise
        user = session.scalar(query)
        if user is None:
            raise
    return check_user(user)
