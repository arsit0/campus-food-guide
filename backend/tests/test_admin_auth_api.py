from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from threading import Event
from uuid import uuid4
from unittest.mock import Mock, call

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, inspect, select, text, update
from sqlalchemy.orm import Session

from app.cli import admin_access, create_admin
from app.core.admin_security import hash_password, token_digest
from app.core.config import Settings, get_settings
from app.core.security import issue_token
from app.db.models import EXPECTED_TABLES, get_existing_models
from app.db.session import get_engine
from app.main import app
from app.schemas.admin_auth import AdminLoginRequest
from app.services import admin_auth_service
from app.services.admin_auth_service import AdminAuthService
from test_admin_auth_unit import PASSWORD
from test_auth_unit import KEY

pytestmark = pytest.mark.skipif(os.getenv('RUN_DB_INTEGRATION')!='1',reason='requires isolated MySQL 8.0.46')


@pytest.fixture
def admin_db():
    engine = get_engine()
    before = set(inspect(engine).get_table_names())
    assert before == EXPECTED_TABLES
    models = get_existing_models(engine).by_table
    User, Credential, Stored = [models[x] for x in ['app_user','admin_credential','admin_session']]
    username = 'a08_'+uuid4().hex[:16]
    with Session(engine,expire_on_commit=False) as session:
        assert session.scalar(text('SELECT VERSION()')).startswith('8.0.46')
        uid = AdminAuthService(session).initialize_admin(AdminLoginRequest(username=username,password=PASSWORD))
        user = User(nickname=username,role='user',status='active')
        session.add(user)
        session.commit()
        ordinary_id = user.user_id
    settings = Settings(_env_file=None,environment='test',user_jwt_secret=KEY,wechat_mock_login_enabled=False)
    app.dependency_overrides[get_settings] = lambda:settings
    statements = []
    def capture(conn,cursor,statement,parameters,context,executemany):
        statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        with TestClient(app,raise_server_exceptions=False) as client:
            yield client,engine,models,uid,username,ordinary_id,settings,statements
    finally:
        app.dependency_overrides.clear()
        event.remove(engine,'before_cursor_execute',capture)
        with Session(engine) as session:
            ids = select(User.user_id).where(User.nickname==username)
            session.execute(Stored.__table__.delete().where(Stored.admin_user_id.in_(select(Credential.user_id).where(Credential.username.startswith(username)))))
            admin_ids = session.scalars(select(Credential.user_id).where(Credential.username.startswith(username))).all()
            session.execute(Credential.__table__.delete().where(Credential.user_id.in_(admin_ids)))
            session.execute(User.__table__.delete().where(User.user_id.in_([uid,ordinary_id]+admin_ids)))
            session.commit()
        assert set(inspect(engine).get_table_names()) == before
        assert not any(s.lstrip().upper().startswith(('CREATE ','ALTER ','DROP ')) for s in statements)


def bearer(token):
    return {'Authorization':'Bearer '+token}


def login(fixture,password=PASSWORD,username=None,expected=200):
    client,_,_,_,name,*_ = fixture
    response = client.post('/api/admin/auth/login',json={'username':username or name,'password':password})
    assert response.status_code == expected,response.text
    return response.json()


def error(response,status,code):
    assert response.status_code==status,response.text
    body=response.json()
    assert body['error']['code']==code and body['request_id']
    return body['error']


def test_login_me_hash_and_last_used(admin_db,caplog):
    client,engine,m,uid,name,*_ = admin_db
    data=login(admin_db)['data']
    token=data['access_token']
    assert set(data)=={'access_token','token_type','expires_in','expires_at','admin'}
    assert data['admin']==dict(user_id=uid,username=name,role='admin')
    assert data['expires_in']==28800 and data['expires_at'].endswith('Z')
    with Session(engine) as session:
        stored=session.get(m['admin_session'],token_digest(token))
        assert stored is not None and stored.last_used_at is None
        assert stored.expires_at-stored.created_at==timedelta(hours=8)
        assert len(stored.token_hash)==32 and token.encode() not in stored.token_hash
        credential=session.get(m['admin_credential'],uid)
        assert credential.last_login_at is not None and credential.failed_login_attempts==0
        assert credential.password_hash.startswith('$argon2id$')
    response=client.get('/api/admin/me',headers=bearer(token))
    assert response.json()=={'data':dict(user_id=uid,username=name,role='admin',status='active')}
    with Session(engine) as session:
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is not None
    for secret in [token,PASSWORD,'$argon2id$']:
        assert secret not in caplog.text


def test_uniform_login_errors_dummy_lockout_and_expiry(admin_db,monkeypatch):
    client,engine,m,uid,name,*_ = admin_db
    original=admin_auth_service.verify_password
    hashes=[]
    def verify(phc,password):
        hashes.append(phc)
        return original(phc,password)
    monkeypatch.setattr(admin_auth_service,'verify_password',verify)
    unknown=login(admin_db,username=name+'x',expected=401)['error']
    assert hashes[-1]==admin_auth_service.DUMMY_HASH
    for index in range(1,6):
        body=login(admin_db,password=PASSWORD+'wrong',expected=401)
        assert body['error']==unknown
        with Session(engine) as session:
            credential=session.get(m['admin_credential'],uid)
            assert credential.failed_login_attempts==index
            if index==5:
                now=session.scalar(select(func.utc_timestamp()))
                assert timedelta(seconds=890)<=credential.locked_until-now<=timedelta(seconds=900)
    login(admin_db,expected=401)  # correct password while locked still fails
    with Session(engine) as session:
        credential=session.get(m['admin_credential'],uid)
        assert credential.failed_login_attempts==5
        credential.locked_until=session.scalar(select(func.utc_timestamp()))-timedelta(seconds=1)
        session.commit()
    login(admin_db,password=PASSWORD+'wrong',expected=401)
    with Session(engine) as session:
        credential=session.get(m['admin_credential'],uid)
        assert credential.failed_login_attempts==1 and credential.locked_until is None
    login(admin_db)
    with Session(engine) as session:
        credential=session.get(m['admin_credential'],uid)
        assert credential.failed_login_attempts==0 and credential.locked_until is None


def test_concurrent_failed_logins_count_serialized(admin_db):
    engine,m,uid,name=admin_db[1:5]
    def fail(_):
        with TestClient(app,raise_server_exceptions=False) as client:
            return client.post('/api/admin/auth/login',json={'username':name,'password':PASSWORD+'wrong'}).status_code
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(fail,range(5)))==[401]*5
    with Session(engine) as session:
        credential=session.get(m['admin_credential'],uid)
        assert credential.failed_login_attempts==5 and credential.locked_until is not None


@pytest.mark.parametrize('change',['user_disabled','credential_disabled','role'])
def test_disable_revokes_all_and_reenable_never_resurrects(admin_db,change):
    client,engine,m,uid,name,*_=admin_db
    tokens=[login(admin_db)['data']['access_token'] for _ in range(2)]
    target=m['admin_credential'] if change=='credential_disabled' else m['app_user']
    values={'role':'user'} if change=='role' else {'status':'disabled'}
    with Session(engine) as session:
        session.execute(update(target).where(target.user_id==uid).values(**values))
        session.commit()
    error(client.get('/api/admin/me',headers=bearer(tokens[0])),403,'FORBIDDEN' if change=='role' else 'ACCOUNT_DISABLED')
    assert login(admin_db,expected=401)['error']['code']=='AUTH_INVALID'
    with Session(engine) as session:
        assert all(s.revoked_at is not None for s in session.scalars(select(m['admin_session']).where(m['admin_session'].admin_user_id==uid)))
        session.execute(update(target).where(target.user_id==uid).values(**({'role':'admin'} if change=='role' else {'status':'active'})))
        session.commit()
    for token in tokens:
        error(client.get('/api/admin/me',headers=bearer(token)),401,'AUTH_INVALID')


@pytest.mark.parametrize('scope', ['credential', 'account', 'role'])
def test_silent_disable_and_restore_revokes_both_sessions(admin_db, scope):
    client, engine, m, uid, *_ = admin_db
    tokens = [login(admin_db)['data']['access_token'] for _ in range(2)]
    assert admin_access.main(['disable', scope, str(uid)]) == 0
    # Inspect the transaction before restoring access, without invoking auth.
    with Session(engine) as session:
        credential = session.get(m['admin_credential'], uid)
        user = session.get(m['app_user'], uid)
        assert credential.status == ('disabled' if scope == 'credential' else 'active')
        assert user.status == ('disabled' if scope == 'account' else 'active')
        assert user.role == ('user' if scope == 'role' else 'admin')
        for token in tokens:
            assert session.get(m['admin_session'], token_digest(token)).revoked_at is not None
    assert admin_access.main(['enable', scope, str(uid)]) == 0
    for token in tokens:
        error(client.get('/api/admin/me', headers=bearer(token)), 401, 'AUTH_INVALID')
    fresh = login(admin_db)['data']['access_token']
    assert admin_access.main(['enable', scope, str(uid)]) == 0
    assert client.get('/api/admin/me', headers=bearer(fresh)).status_code == 200


def test_admin_access_requires_existing_credential(admin_db):
    _, engine, m, _, _, ordinary, *_ = admin_db
    assert admin_access.main(['enable', 'role', str(ordinary)]) == 1
    with Session(engine) as session:
        assert session.get(m['app_user'], ordinary).role == 'user'


@pytest.mark.parametrize('scope', ['credential', 'account', 'role'])
def test_disable_rolls_back_state_and_revocation(admin_db, monkeypatch, scope):
    client, engine, m, uid, *_ = admin_db
    token = login(admin_db)['data']['access_token']
    with Session(engine, autoflush=False) as session:
        service = AdminAuthService(session)
        revoke = service.repo.revoke_all_admin_sessions

        def fail_after_revoke(user_id, now):
            revoke(user_id, now)
            assert session.get(m['admin_session'], token_digest(token)).revoked_at is not None
            raise RuntimeError('synthetic revocation failure')

        monkeypatch.setattr(service.repo, 'revoke_all_admin_sessions', fail_after_revoke)
        with pytest.raises(RuntimeError, match='synthetic revocation failure'):
            service.set_admin_access(uid, scope, enabled=False)
        assert not session.in_transaction()
    with Session(engine) as session:
        assert session.get(m['admin_credential'], uid).status == 'active'
        user = session.get(m['app_user'], uid)
        assert (user.status, user.role) == ('active', 'admin')
        assert session.get(m['admin_session'], token_digest(token)).revoked_at is None
    assert client.get('/api/admin/me', headers=bearer(token)).status_code == 200


@pytest.mark.parametrize('first', ['authenticate', 'disable'])
def test_admin_disable_serializes_with_authentication(admin_db, first, wait_for_identity_lock):
    client, engine, m, uid, *_ = admin_db
    token = login(admin_db)['data']['access_token']
    locked, release = Event(), Event()
    blocker = None

    def pause_before_commit(session):
        nonlocal blocker
        blocker = session.scalar(text('SELECT CONNECTION_ID()'))
        locked.set()
        assert release.wait(15)

    def disable():
        with Session(engine, autoflush=False) as session:
            if first == 'disable':
                event.listen(session, 'before_commit', pause_before_commit)
            AdminAuthService(session).set_admin_access(uid, 'credential', enabled=False)

    def authenticate():
        if first == 'disable':
            error(client.get('/api/admin/me', headers=bearer(token)), 401, 'AUTH_INVALID')
        else:
            with Session(engine) as session:
                assert AdminAuthService(session).authenticate(token).user_id == uid
                pause_before_commit(session)
                session.commit()

    operations = (disable, authenticate) if first == 'disable' else (authenticate, disable)
    with ThreadPoolExecutor(max_workers=2) as pool:
        owner = pool.submit(operations[0])
        try:
            assert locked.wait(10)
            waiter = pool.submit(operations[1])
            wait_for_identity_lock(engine, blocker, waiter)
        finally:
            release.set()
        owner.result(timeout=10)
        waiter.result(timeout=10)
    with Session(engine) as session:
        assert session.get(m['admin_credential'], uid).status == 'disabled'
        assert session.get(m['admin_session'], token_digest(token)).revoked_at is not None
    error(client.get('/api/admin/me', headers=bearer(token)), 401, 'AUTH_INVALID')


def test_tokens_logout_independence_and_expiration(admin_db):
    client,engine,m,uid,name,*_=admin_db
    first,second=[login(admin_db)['data']['access_token'] for _ in range(2)]
    assert first!=second
    error(client.get('/api/admin/me'),401,'AUTH_REQUIRED')
    for token in ['adm_short','adm_'+'a'*43,first[:-1],first+'x']:
        error(client.get('/api/admin/me',headers=bearer(token)),401,'AUTH_INVALID')
    response=client.post('/api/admin/auth/logout',headers=bearer(first))
    assert response.json()=={'data':{'logged_out':True}}
    error(client.get('/api/admin/me',headers=bearer(first)),401,'AUTH_INVALID')
    assert client.get('/api/admin/me',headers=bearer(second)).status_code==200
    with Session(engine) as session:
        stored=session.get(m['admin_session'],token_digest(second))
        now=session.scalar(select(func.utc_timestamp()))
        stored.created_at=now-timedelta(hours=9)
        stored.expires_at=now-timedelta(hours=1)
        session.commit()
    error(client.get('/api/admin/me',headers=bearer(second)),401,'AUTH_EXPIRED')


def test_ordinary_and_admin_credentials_are_isolated(admin_db):
    client,_,_,_,_,ordinary,settings,*_=admin_db
    user_token=issue_token(ordinary,settings)[0]
    for method,path in [('GET','/api/admin/me'),('POST','/api/admin/auth/logout')]:
        error(client.request(method,path,headers=bearer(user_token)),403,'FORBIDDEN')
    token=login(admin_db)['data']['access_token']
    for method,path,payload in [('GET','/api/me',None),('POST','/api/dishes/1/rating',{'score':4}),
                                ('POST','/api/dishes/1/favorite',None),('DELETE','/api/restaurants/1/favorite',None)]:
        error(client.request(method,path,headers=bearer(token),json=payload),403,'FORBIDDEN')


@pytest.mark.parametrize('payload',[{}, {'username':'.admin','password':PASSWORD},
    {'username':'Admin','password':PASSWORD},{'username':'admin','password':'short'},
    {'username':'admin','password':True},{'username':'admin','password':PASSWORD,'role':'admin'}])
def test_login_validation(admin_db,payload):
    error(admin_db[0].post('/api/admin/auth/login',json=payload),400,'VALIDATION_ERROR')


def test_cli_creation_no_password_output_and_duplicate_rollback(admin_db,monkeypatch,capsys):
    _,engine,m,uid,name,*_=admin_db
    monkeypatch.setattr('builtins.input',lambda prompt:name+'cli')
    calls=[]
    def no_echo(prompt):
        calls.append(prompt)
        return PASSWORD
    monkeypatch.setattr(create_admin,'getpass',no_echo)
    assert create_admin.main([])==0
    assert len(calls)==2
    output=capsys.readouterr()
    assert name+'cli' in output.out and PASSWORD not in output.out+output.err and '$argon2' not in output.out+output.err
    with Session(engine) as session:
        credential=session.scalar(select(m['admin_credential']).where(m['admin_credential'].username==name+'cli'))
        user=session.get(m['app_user'],credential.user_id)
        assert user.openid is None and user.role=='admin' and user.status=='active'
        before=session.scalar(select(func.count()).select_from(m['app_user']))
    assert create_admin.main([])==1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(m['app_user']))==before


def test_concurrent_logout_prevents_later_auth_success(admin_db,monkeypatch):
    _,_,_,_,_,*_=admin_db
    token=login(admin_db)['data']['access_token']
    entered,release,started,finished=Event(),Event(),Event(),Event()
    original=AdminAuthService.logout
    def held_logout(self,admin):
        entered.set()
        assert release.wait(timeout=10)
        original(self,admin)
    monkeypatch.setattr(AdminAuthService,'logout',held_logout)
    def logout():
        with TestClient(app,raise_server_exceptions=False) as client:
            return client.post('/api/admin/auth/logout',headers=bearer(token))
    def me():
        started.set()
        with TestClient(app,raise_server_exceptions=False) as client:
            response=client.get('/api/admin/me',headers=bearer(token))
            finished.set()
            return response
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(logout)
        assert entered.wait(timeout=10)
        second=pool.submit(me)
        assert started.wait(timeout=10)
        try:
            assert not finished.wait(timeout=.2)
        finally:
            release.set()
        assert first.result().status_code==200
        error(second.result(),401,'AUTH_INVALID')


def test_revoke_service_and_commit_failure(admin_db,monkeypatch):
    client,engine,m,uid,*_=admin_db
    token=login(admin_db)['data']['access_token']
    with Session(engine) as session:
        AdminAuthService(session).revoke_all_admin_sessions(uid)
    error(client.get('/api/admin/me',headers=bearer(token)),401,'AUTH_INVALID')
    token=login(admin_db)['data']['access_token']
    def fail(self):
        raise RuntimeError('private storage detail')
    with monkeypatch.context() as patch:
        patch.setattr(Session,'commit',fail)
        response=client.post('/api/admin/auth/logout',headers=bearer(token))
    error(response,500,'INTERNAL_ERROR')
    assert 'private storage detail' not in response.text
    assert client.get('/api/admin/me',headers=bearer(token)).status_code==200


@pytest.mark.parametrize('scenario',[
    'unknown','credential_disabled','user_disabled','role','locked','wrong_password','correct_password',
])
def test_login_verification_cost_and_state(admin_db,monkeypatch,scenario):
    client,engine,m,uid,name,*_=admin_db
    disabled=scenario in ('credential_disabled','user_disabled','role')
    if disabled:
        # Login rejection itself must revoke every session, without relying on /admin/me.
        for _ in range(2):
            login(admin_db)
    with Session(engine) as session:
        credential=session.get(m['admin_credential'],uid)
        real_hash=credential.password_hash
        credential.failed_login_attempts=5 if scenario=='locked' else 2
        if scenario=='locked':
            credential.locked_until=session.scalar(select(func.utc_timestamp()))+timedelta(minutes=15)
        if scenario=='credential_disabled':
            credential.status='disabled'
        if scenario=='user_disabled':
            session.get(m['app_user'],uid).status='disabled'
        if scenario=='role':
            session.get(m['app_user'],uid).role='user'
        session.commit()
        before=(credential.failed_login_attempts,credential.locked_until)
    original=admin_auth_service.verify_password
    def verify(phc,password):
        if disabled:
            # A separate Session can see the revocation at verification time: it was committed.
            with Session(engine) as session:
                stored=session.scalars(select(m['admin_session']).where(m['admin_session'].admin_user_id==uid)).all()
                assert len(stored)==2 and all(s.revoked_at is not None for s in stored)
        return original(phc,password)
    spy=Mock(side_effect=verify)
    monkeypatch.setattr(admin_auth_service,'verify_password',spy)
    password=PASSWORD+'wrong' if scenario=='wrong_password' else PASSWORD
    response=login(admin_db,password=password,username=name+'x' if scenario=='unknown' else name,
                   expected=200 if scenario=='correct_password' else 401)
    use_real=scenario in ('wrong_password','correct_password')
    assert spy.call_args_list==[call(real_hash if use_real else admin_auth_service.DUMMY_HASH,password)]
    if scenario=='correct_password':
        assert response['data']['access_token'].startswith('adm_')
        assert response['data']['expires_in']==28800
    else:
        assert response['error']=={'code':'AUTH_INVALID','message':'登录凭据无效','details':{}}
    with Session(engine) as session:
        credential=session.get(m['admin_credential'],uid)
        if scenario=='wrong_password':
            assert (credential.failed_login_attempts,credential.locked_until)==(3,None)
        elif scenario=='correct_password':
            assert (credential.failed_login_attempts,credential.locked_until)==(0,None)
        else:
            assert (credential.failed_login_attempts,credential.locked_until)==before
        if disabled:
            stored=session.scalars(select(m['admin_session']).where(m['admin_session'].admin_user_id==uid)).all()
            assert len(stored)==2 and all(s.revoked_at is not None for s in stored)


@pytest.mark.parametrize('scenario',['credential_disabled','user_disabled','role'])
def test_dummy_verification_failure_cannot_rollback_revocation(admin_db,monkeypatch,scenario):
    client,engine,m,uid,name,*_=admin_db
    for _ in range(2):
        login(admin_db)
    target=m['admin_credential'] if scenario=='credential_disabled' else m['app_user']
    with Session(engine) as session:
        session.execute(update(target).where(target.user_id==uid).values(**(
            {'role':'user'} if scenario=='role' else {'status':'disabled'})))
        session.commit()
    def fail(phc,password):
        assert phc==admin_auth_service.DUMMY_HASH and password==PASSWORD
        raise RuntimeError('synthetic verification failure')
    spy=Mock(side_effect=fail)
    monkeypatch.setattr(admin_auth_service,'verify_password',spy)
    response=client.post('/api/admin/auth/login',json={'username':name,'password':PASSWORD})
    error(response,500,'INTERNAL_ERROR')
    spy.assert_called_once_with(admin_auth_service.DUMMY_HASH,PASSWORD)
    assert 'synthetic verification failure' not in response.text
    with Session(engine) as session:
        stored=session.scalars(select(m['admin_session']).where(m['admin_session'].admin_user_id==uid)).all()
        assert len(stored)==2 and all(s.revoked_at is not None for s in stored)
