import os
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import issue_token
from app.db.models import EXPECTED_TABLES, get_user_model
from app.db.session import get_db, get_engine
from app.main import app
from app.services.auth_service import find_or_create_user, wechat_client
from test_auth_unit import KEY, claims_now

pytestmark = pytest.mark.skipif(os.getenv('RUN_DB_INTEGRATION') != '1',reason='requires isolated MySQL 8.0.46')


@pytest.fixture
def auth():
    engine = get_engine()
    before = set(inspect(engine).get_table_names())
    assert before == EXPECTED_TABLES
    model = get_user_model(engine)
    prefix = 'be03_'+uuid4().hex
    settings = Settings(_env_file=None,environment='test',user_jwt_secret=KEY,
                        wechat_app_id='test-app',wechat_app_secret='test-secret',wechat_mock_login_enabled=False)
    def transport(request):
        code = request.url.params['js_code']
        if code == 'invalid':
            return httpx.Response(200,json={'errcode':40029})
        return httpx.Response(200,json={'openid':prefix+code,'session_key':'never-log-session-key'})
    def client_dependency():
        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            yield client
    app.dependency_overrides[get_settings] = lambda:settings
    app.dependency_overrides[wechat_client] = client_dependency
    # Use genuine independent Sessions: login commits must be visible from other requests.
    statements = []
    def capture(conn,cursor,statement,parameters,context,executemany):
        statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        with TestClient(app,raise_server_exceptions=False) as client:
            yield client,engine,model,prefix,settings,statements
    finally:
        event.remove(engine,'before_cursor_execute',capture)
        app.dependency_overrides.clear()
        with Session(engine) as session:
            session.execute(delete(model).where(model.openid.startswith(prefix)))
            session.commit()
        assert set(inspect(engine).get_table_names()) == before
        assert not any(s.lstrip().upper().startswith(('CREATE ','ALTER ','DROP ')) for s in statements)


def login(client,code='one'):
    response = client.post('/api/auth/wechat',json={'code':code})
    assert response.status_code == 200,response.text
    return response.json()['data']


def header(token):
    return {'Authorization':'Bearer '+token}


def error(response,status,code):
    assert response.status_code == status,response.text
    body = response.json()
    assert body['error']['code'] == code
    assert body['request_id']
    if 'x-request-id' in response.headers:
        assert body['request_id'] == response.headers['x-request-id']
    assert body['error']['details'] == {}


def test_create_reuse_isolation_and_response(auth,caplog):
    client,engine,model,prefix,settings,statements = auth
    first = login(client)
    second = login(client,'two')
    repeat = login(client)
    assert first['user'] == repeat['user']
    assert first['user']['user_id'] != second['user']['user_id']
    assert first['access_token'] != second['access_token']
    assert set(first) == {'access_token','token_type','expires_in','expires_at','user'}
    assert set(first['user']) == {'user_id','nickname','avatar_url','role'}
    assert first['user']['nickname'] is None and first['user']['avatar_url'] is None
    assert first['expires_in'] == 604800 and first['expires_at'].endswith('Z')
    with Session(engine) as session:
        users = session.scalars(select(model).where(model.openid.startswith(prefix))).all()
        assert len(users) == 2
        assert all(user.status=='active' and user.role=='user' for user in users)
        session.execute(update(model).where(model.user_id==first['user']['user_id']).values(nickname='new-name'))
        session.commit()
    for data in [first,second]:
        response = client.get('/api/me',headers=header(data['access_token']))
        assert response.status_code == 200
        me = response.json()['data']
        assert me['user_id'] == data['user']['user_id']
        assert set(me) == {'user_id','nickname','avatar_url','role','created_at'}
        assert me['created_at'].endswith('Z')
        assert abs((datetime.now(timezone.utc)-datetime.fromisoformat(me['created_at'])).total_seconds()) < 60
        assert me['nickname'] == ('new-name' if data is first else None)
    for secret in [prefix,'test-secret','never-log-session-key',first['access_token']]:
        assert secret not in caplog.text


@pytest.mark.parametrize('payload',[{}, {'code':''},{'code':'   '},{'code':1},
    {'code':'one','openid':'forged'},{'code':'one','user_id':1},{'code':'one','role':'admin'},
    {'code':'one','nickname':'new'}])
def test_request_rejects_forgery(auth,payload):
    client,engine,model,prefix,*_ = auth
    response = client.post('/api/auth/wechat',json=payload)
    assert response.status_code == 400
    assert response.json()['error']['code'] == 'VALIDATION_ERROR'
    with Session(engine) as session:
        assert session.scalar(select(model).where(model.openid.startswith(prefix))) is None


def test_auth_failures_and_live_database_state(auth):
    client,engine,model,prefix,settings,_ = auth
    data = login(client)
    uid = data['user']['user_id']
    error(client.get('/api/me'),401,'AUTH_REQUIRED')
    for value in ['','Basic abc','Bearer','Bearer a b','Bearer garbage']:
        error(client.get('/api/me',headers={'Authorization':value}),401,'AUTH_INVALID')
    error(client.get('/api/me',headers=header('adm_synthetic')),403,'FORBIDDEN')
    error(client.post('/api/auth/wechat',json={'code':'invalid'}),401,'AUTH_INVALID')
    for changes,expected in [({'iat':1,'exp':604801},'AUTH_EXPIRED'),
                              ({'iss':'wrong'},'AUTH_INVALID'),({'role':'admin'},'FORBIDDEN'),
                              ({'sub':'18446744073709551615'},'AUTH_INVALID')]:
        token = jwt.encode({**claims_now(),'sub':str(uid),**changes},KEY,algorithm='HS256')
        error(client.get('/api/me',headers=header(token)),403 if expected=='FORBIDDEN' else 401,expected)
    wrong = jwt.encode({**claims_now(),'sub':str(uid)},'wrong-key-with-at-least-thirty-two-bytes',algorithm='HS256')
    error(client.get('/api/me',headers=header(wrong)),401,'AUTH_INVALID')
    for values,code in [({'status':'disabled'},'ACCOUNT_DISABLED'),({'status':'active','role':'admin'},'FORBIDDEN')]:
        with Session(engine) as session:
            session.execute(update(model).where(model.user_id==uid).values(**values))
            session.commit()
        error(client.get('/api/me',headers=header(data['access_token'])),403,code)
        error(client.post('/api/auth/wechat',json={'code':'one'}),403,code)
    with Session(engine) as session:
        assert session.get(model,uid).role == 'admin'


def test_concurrent_first_login_unique_race(auth,monkeypatch):
    _,engine,model,prefix,*_ = auth
    barrier = Barrier(2)
    original = Session.scalar
    def synchronized_query(self,*args,**kwargs):
        result = original(self,*args,**kwargs)
        if not self.info.get('first_lookup_done'):
            self.info['first_lookup_done'] = True
            assert result is None
            barrier.wait(timeout=10)
        return result
    monkeypatch.setattr(Session,'scalar',synchronized_query)
    def worker():
        with Session(engine,expire_on_commit=False) as session:
            return find_or_create_user(session,prefix+'race').user_id
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _:worker(),range(2)))
    assert results[0] == results[1]


def test_unrelated_integrity_error_is_not_swallowed(auth,monkeypatch):
    _,engine,model,prefix,*_ = auth
    class ForeignKeyFailure(Exception):
        pass
    def fail_commit(self):
        raise IntegrityError('synthetic',{},ForeignKeyFailure(1452,'synthetic'))
    monkeypatch.setattr(Session,'commit',fail_commit)
    with Session(engine) as session,pytest.raises(IntegrityError):
        find_or_create_user(session,prefix+'failure')
    monkeypatch.undo()


@pytest.mark.parametrize('values,code',[({'status':'disabled'},'ACCOUNT_DISABLED'),({'role':'admin'},'FORBIDDEN')])
def test_unique_race_rechecks_winning_identity(auth,monkeypatch,values,code):
    client,engine,model,prefix,*_ = auth
    data = login(client)
    with Session(engine) as session:
        session.execute(update(model).where(model.user_id==data['user']['user_id']).values(**values))
        session.commit()
    original = Session.scalar
    def miss_once(self,*args,**kwargs):
        if not self.info.get('first_lookup_done'):
            self.info['first_lookup_done'] = True
            return None  # Simulate a lookup before the winning request committed.
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Session,'scalar',miss_once)
    error(client.post('/api/auth/wechat',json={'code':'one'}),403,code)


def test_commit_failure_never_returns_token(auth,monkeypatch):
    client,engine,model,prefix,*_ = auth
    def fail(self):
        raise RuntimeError('private database detail must not escape')
    with monkeypatch.context() as patch:
        patch.setattr(Session,'commit',fail)
        response = client.post('/api/auth/wechat',json={'code':'failure'})
    error(response,500,'INTERNAL_ERROR')
    assert 'private database detail' not in response.text and 'access_token' not in response.text
    monkeypatch.undo()
    with Session(engine) as session:
        assert session.scalar(select(model).where(model.openid==prefix+'failure')) is None
