from datetime import datetime, timezone
import logging

import httpx
import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import APIError
from app.core.logging_config import redact_sensitive_text
from app.core.security import decode_token, issue_token, ISSUER, TOKEN_LIFETIME
from app.services.auth_service import exchange_code, MOCK_IDENTITIES

KEY = 'unit-only-synthetic-key-with-at-least-32-bytes-and-64-bytes-for-test-algorithms'


@pytest.fixture
def settings():
    return Settings(_env_file=None, environment='test', user_jwt_secret=KEY,
                    wechat_app_id='synthetic-app-id', wechat_app_secret='synthetic-app-secret',
                    wechat_mock_login_enabled=False)


def assert_error(code, call):
    with pytest.raises(APIError) as caught:
        call()
    assert caught.value.code == code


def test_exchange_and_logging(settings, caplog):
    def transport(request):
        assert request.url.path == '/sns/jscode2session'
        assert dict(request.url.params) == {'appid':'synthetic-app-id','secret':'synthetic-app-secret',
                                           'js_code':'synthetic-code', 'grant_type':'authorization_code'}
        assert request.extensions['timeout']['read'] == 5
        return httpx.Response(200, json={'openid':'synthetic-openid','session_key':'synthetic-session-key'})
    with caplog.at_level(logging.DEBUG), httpx.Client(transport=httpx.MockTransport(transport)) as client:
        assert exchange_code('synthetic-code', settings, client) == 'synthetic-openid'
    for secret in ['synthetic-code','synthetic-app-secret','synthetic-openid','synthetic-session-key']:
        assert secret not in caplog.text
    assert 'jscode2session?' not in caplog.text


@pytest.mark.parametrize('payload,expected', [
    ({'errcode':40029},'AUTH_INVALID'), ({'errcode':40163},'AUTH_INVALID'),
    ({'errcode':-1,'errmsg':'secret'},'INTERNAL_ERROR'),
    ({},'INTERNAL_ERROR'), ([], 'INTERNAL_ERROR'), ({'openid':3},'INTERNAL_ERROR'),
    ({'openid':'   '},'INTERNAL_ERROR'), ({'openid':'x'*129},'INTERNAL_ERROR'),
    ({'openid':'x','errcode':'0'},'INTERNAL_ERROR'),
])
def test_upstream_payloads(settings,payload,expected):
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=payload))) as client:
        assert_error(expected,lambda:exchange_code('code',settings,client))


@pytest.mark.parametrize('mode', ['timeout','connect','json','http','redirect'])
def test_upstream_failures(settings,mode):
    calls = []
    def transport(request):
        calls.append(request)
        if mode == 'timeout':
            raise httpx.ReadTimeout('sensitive raw exception')
        if mode == 'connect':
            raise httpx.ConnectError('sensitive raw exception')
        return httpx.Response({'json':200,'http':503,'redirect':302}[mode],content=b'bad-json',
                              headers={'location':'https://example.invalid/'})
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        assert_error('INTERNAL_ERROR',lambda:exchange_code('code',settings,client))
    assert len(calls) == 1


@pytest.mark.parametrize('field',['wechat_app_id','wechat_app_secret'])
def test_missing_wechat_config(settings,field):
    settings = Settings(_env_file=None,**{**settings.model_dump(),field:''})
    assert_error('INTERNAL_ERROR',lambda:exchange_code('code',settings,None))


def test_jwt_roundtrip(settings):
    token, expiry = issue_token(123,settings)
    claims = decode_token(token,settings)
    assert set(claims) == {'sub','role','iat','exp','iss'}
    assert claims['sub'] == '123' and claims['role'] == 'user' and claims['iss'] == ISSUER
    assert claims['exp']-claims['iat'] == TOKEN_LIFETIME
    assert expiry.timestamp() == claims['exp']
    assert jwt.get_unverified_header(token)['alg'] == 'HS256'


def claims_now():
    now = int(datetime.now(timezone.utc).timestamp())
    return dict(sub='1',role='user',iat=now,exp=now+TOKEN_LIFETIME,iss=ISSUER)


@pytest.mark.parametrize('change', [
    {'sub':'0'}, {'sub':'-1'}, {'sub':'abc'}, {'sub':1}, {'sub':'01'},
    {'sub':'18446744073709551616'}, {'iat':'1'}, {'exp':True},
    {'iss':'other'}, {'role':None}, {'exp':None},
])
def test_illegal_claims(settings,change):
    token = jwt.encode({**claims_now(),**change},KEY,algorithm='HS256')
    expected = 'AUTH_INVALID'
    assert_error(expected,lambda:decode_token(token,settings))


@pytest.mark.parametrize('missing',['sub','role','iat','exp','iss'])
def test_required_claims(settings,missing):
    claims = claims_now()
    del claims[missing]
    assert_error('AUTH_INVALID',lambda:decode_token(jwt.encode(claims,KEY,algorithm='HS256'),settings))


@pytest.mark.parametrize('algorithm',['HS384','HS512','none'])
def test_algorithms_rejected(settings,algorithm):
    token = jwt.encode(claims_now(),None if algorithm=='none' else KEY,algorithm=algorithm)
    assert_error('AUTH_INVALID',lambda:decode_token(token,settings))


def test_expiry_signature_and_role(settings):
    claims = claims_now()
    claims.update(iat=1,exp=1+TOKEN_LIFETIME)
    assert_error('AUTH_EXPIRED',lambda:decode_token(jwt.encode(claims,KEY,algorithm='HS256'),settings))
    bad = jwt.encode(claims_now(),'wrong-secret-of-at-least-thirty-two-bytes',algorithm='HS256')
    assert_error('AUTH_INVALID',lambda:decode_token(bad,settings))
    assert_error('AUTH_INVALID',lambda:decode_token('garbage',settings))
    assert_error('FORBIDDEN',lambda:decode_token(jwt.encode({**claims_now(),'role':'admin'},KEY,algorithm='HS256'),settings))


@pytest.mark.parametrize('secret',['','a'*31])
def test_missing_or_short_signing_key(settings,secret):
    settings = Settings(_env_file=None,user_jwt_secret=secret)
    assert_error('INTERNAL_ERROR',lambda:issue_token(1,settings))
    assert_error('INTERNAL_ERROR',lambda:decode_token('token',settings))


@pytest.mark.parametrize('environment',['test','production','staging','Development'])
def test_mock_environment_rejected(environment):
    with pytest.raises(ValidationError):
        Settings(_env_file=None,environment=environment,wechat_mock_login_enabled=True)


def test_mock_fixed_identities_and_default(settings):
    assert Settings(_env_file=None).wechat_mock_login_enabled is False
    development = Settings(_env_file=None,environment='development',wechat_mock_login_enabled=True)
    for code, identity in MOCK_IDENTITIES.items():
        assert exchange_code(code,development,None) == identity
    assert_error('AUTH_INVALID',lambda:exchange_code('openid=admin',development,None))
    # Disabled switch must use the WeChat HTTP exchange, even for a dev code.
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'openid':'from-server'}))) as client:
        assert exchange_code('dev-user-1',settings,client) == 'from-server'


def test_redaction_covers_auth_fields(settings):
    token, _ = issue_token(1,settings)
    message = f'session_key=hide1 js_code=hide2 secret=hide3 code=hide4 openid=hide5 Authorization: Bearer {token}'
    redacted = redact_sensitive_text(message)
    assert token not in redacted
    assert all('hide'+str(i) not in redacted for i in range(1,6))
