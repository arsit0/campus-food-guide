import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import issue_token
from app.db.models import EXPECTED_TABLES, get_user_model
from app.db.session import get_engine
from app.main import app
from app.repositories.engagement_repository import EngagementRepository
from test_auth_unit import KEY, claims_now

pytestmark = pytest.mark.skipif(os.getenv('RUN_DB_INTEGRATION') != '1',reason='requires isolated MySQL 8.0.46')


@pytest.fixture
def engagement():
    engine = get_engine()
    before = set(inspect(engine).get_table_names())
    assert before == EXPECTED_TABLES
    get_user_model(engine)
    prefix = 'be04_'+uuid4().hex[:12]
    settings = Settings(_env_file=None,environment='test',user_jwt_secret=KEY,wechat_mock_login_enabled=False)
    with engine.begin() as conn:
        assert conn.scalar(text('SELECT VERSION()')).startswith('8.0.46')
        def insert(table,**values):
            return conn.execute(text(f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join(':'+k for k in values)})"),values).lastrowid
        users = [insert('app_user',nickname=prefix,role='user',status='active') for _ in range(2)]
        category = insert('category',category_name=prefix)
        restaurants = [insert('restaurant',name=prefix+str(i),address='test',latitude=22.799534,
                              longitude=113.959910,status='active' if i<2 else 'offline') for i in range(3)]
        dishes = [insert('dish',restaurant_id=restaurants[ri],category_id=category,dish_name=prefix+str(i),
                         initial_score=initial,status=status) for i,(ri,initial,status) in enumerate([
                             (0,4,'active'),(0,None,'active'),(1,3,'active'),(0,5,'offline'),(2,5,'active')])]
    headers = [{'Authorization':'Bearer '+issue_token(user,settings)[0]} for user in users]
    statements = []
    def capture(conn,cursor,statement,parameters,context,executemany):
        statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    app.dependency_overrides[get_settings] = lambda:settings
    try:
        with TestClient(app,raise_server_exceptions=False) as client:
            yield client,engine,users,restaurants,dishes,headers,prefix,statements
    finally:
        app.dependency_overrides.clear()
        event.remove(engine,'before_cursor_execute',capture)
        with engine.begin() as conn:
            for table in ['dish_rating','dish_favorite','favorite']:
                conn.execute(text(f'DELETE FROM {table} WHERE user_id IN (:a,:b)'),dict(a=users[0],b=users[1]))
            conn.execute(text('DELETE FROM dish WHERE category_id=:id'),dict(id=category))
            conn.execute(text('DELETE FROM restaurant WHERE name LIKE :prefix'),dict(prefix=prefix+'%'))
            conn.execute(text('DELETE FROM category WHERE category_id=:id'),dict(id=category))
            conn.execute(text('DELETE FROM app_user WHERE user_id IN (:a,:b)'),dict(a=users[0],b=users[1]))
        assert set(inspect(engine).get_table_names()) == before
        assert not any(s.lstrip().upper().startswith(('CREATE ','ALTER ','DROP ')) for s in statements)
        # BE-07 now serves real note favorites; legacy rating/catalog operations
        # must still never write the note interaction tables.
        assert not any(('note_favorite' in s or 'note_like' in s) and
                       s.lstrip().upper().startswith(('INSERT ','UPDATE ','DELETE ')) for s in statements)


def call(fixture,method,path,*,who=0,expected=200,**kwargs):
    client,_,_,_,_,headers,*_ = fixture
    response = client.request(method,'/api/'+path,headers=headers[who] if who is not None else {},**kwargs)
    assert response.status_code == expected,response.text
    return response.json()


def plural(kind):
    return {'dish':'dishes','restaurant':'restaurants'}[kind]


def test_rating_create_update_isolation_and_statistics(engagement):
    _,engine,users,rs,ds,*_ = engagement
    result = call(engagement,'POST',f'dishes/{ds[0]}/rating',json={'score':4.5})['data']
    assert result == {'dish_id':ds[0],'my_score':4.5,'user_score_average':4.5,'user_rating_count':1,'rating_score':pytest.approx(24.5/6)}
    with engine.begin() as conn:
        conn.execute(text("UPDATE dish_rating SET updated_at='2020-01-01 00:00:00' WHERE user_id=:uid AND dish_id=:did"),dict(uid=users[0],did=ds[0]))
        old = conn.execute(text('SELECT rating_id,created_at,updated_at FROM dish_rating WHERE user_id=:uid AND dish_id=:did'),dict(uid=users[0],did=ds[0])).one()
    call(engagement,'POST',f'dishes/{ds[0]}/rating',json={'score':1.25})
    call(engagement,'POST',f'dishes/{ds[0]}/rating',who=1,json={'score':5})
    result = call(engagement,'POST',f'dishes/{ds[0]}/rating',json={'score':4.5})['data']
    assert result['user_rating_count'] == 2
    assert result['user_score_average'] == 4.75
    assert result['rating_score'] == pytest.approx(29.5/7)
    with engine.connect() as conn:
        new = conn.execute(text('SELECT rating_id,created_at,updated_at FROM dish_rating WHERE user_id=:uid AND dish_id=:did'),dict(uid=users[0],did=ds[0])).one()
        assert new[:2] == old[:2] and new.updated_at > old.updated_at
        assert conn.scalar(text('SELECT COUNT(*) FROM dish_rating WHERE dish_id=:id'),dict(id=ds[0])) == 2
    # Only user ratings; initial-only and neither are also covered by unchanged BE-02 tests.
    result = call(engagement,'POST',f'dishes/{ds[1]}/rating',json={'score':1})['data']
    assert result['rating_score'] == result['user_score_average'] == 1


@pytest.mark.parametrize('payload',[{}, {'score':None},{'score':'4.5'},{'score':True},
    {'score':.99},{'score':5.01},{'score':1.234},{'score':4,'user_id':1},{'score':4,'role':'admin'}])
def test_rating_api_validation(engagement,payload):
    ds = engagement[4]
    body = call(engagement,'POST',f'dishes/{ds[0]}/rating',json=payload,expected=400)
    assert body['error']['code'] == 'VALIDATION_ERROR' and body['request_id']


@pytest.mark.parametrize('value',['NaN','Infinity','-Infinity'])
def test_nonfinite_json_score(engagement,value):
    client,_,_,_,ds,headers,*_ = engagement
    response = client.post(f'/api/dishes/{ds[0]}/rating',content='{"score":'+value+'}',
                           headers={**headers[0],'Content-Type':'application/json'})
    assert response.status_code == 400


@pytest.mark.parametrize('kind',['dish','restaurant'])
def test_favorite_idempotency_and_isolation(engagement,kind):
    _,engine,users,rs,ds,*_ = engagement
    target = ds[0] if kind=='dish' else rs[0]
    path = f'{plural(kind)}/{target}/favorite'
    for _ in range(2):
        assert call(engagement,'POST',path)['data'] == {'is_favorited':True}
    table = 'dish_favorite' if kind=='dish' else 'favorite'
    with engine.connect() as conn:
        assert conn.scalar(text(f'SELECT COUNT(*) FROM {table} WHERE user_id=:id'),dict(id=users[0])) == 1
    assert call(engagement,'DELETE',path,who=1)['data'] == {'is_favorited':False}
    assert call(engagement,'GET',f'me/favorites?type={kind}',who=1)['meta']['total'] == 0
    assert call(engagement,'GET',f'me/favorites?type={kind}')['meta']['total'] == 1
    for _ in range(2):
        assert call(engagement,'DELETE',path)['data'] == {'is_favorited':False}
    assert call(engagement,'GET',f'me/favorites?type={kind}')['meta']['total'] == 0


def test_offline_targets_and_private_lists(engagement):
    _,engine,_,rs,ds,*_ = engagement
    for path in [f'dishes/{ds[3]}/rating',f'dishes/{ds[4]}/rating','dishes/9223372036854775807/rating']:
        assert call(engagement,'POST',path,json={'score':4},expected=404)['error']['code'] == 'NOT_FOUND'
    for kind,ids in [('dish',ds[3:]),('restaurant',[rs[2]])]:
        for target in ids:
            call(engagement,'POST',f'{plural(kind)}/{target}/favorite',expected=404)
            call(engagement,'DELETE',f'{plural(kind)}/{target}/favorite')
    for kind in ['dish','restaurant']:
        for method in ['POST','DELETE']:
            call(engagement,method,f'{plural(kind)}/9223372036854775807/favorite',expected=404)
    for kind,target in [('dish',ds[0]),('restaurant',rs[0])]:
        call(engagement,'POST',f'{plural(kind)}/{target}/favorite')
    with engine.begin() as conn:
        conn.execute(text("UPDATE restaurant SET status='offline' WHERE restaurant_id=:id"),dict(id=rs[0]))
    for kind,target in [('dish',ds[0]),('restaurant',rs[0])]:
        body = call(engagement,'GET',f'me/favorites?type={kind}')
        assert body['meta']['total'] == 1 and body['data']['items'][0]['is_favorited'] is True
        call(engagement,'GET',f'{plural(kind)}/{target}',expected=404)
        call(engagement,'POST',f'{plural(kind)}/{target}/favorite',expected=404)
        call(engagement,'DELETE',f'{plural(kind)}/{target}/favorite')


@pytest.mark.parametrize('kind',['dish','restaurant'])
def test_favorites_pagination_sort_and_note(engagement,kind):
    _,engine,users,rs,ds,*_ = engagement
    targets = ds[:3] if kind=='dish' else rs[:2]
    for target in targets:
        call(engagement,'POST',f'{plural(kind)}/{target}/favorite')
    table = 'dish_favorite' if kind=='dish' else 'favorite'
    with engine.begin() as conn:
        conn.execute(text(f"UPDATE {table} SET created_at='2026-01-01 00:00:00' WHERE user_id=:id"),dict(id=users[0]))
    ids = []
    for page in range(1,len(targets)+1):
        body = call(engagement,'GET',f'me/favorites?type={kind}&page_size=1&page={page}')
        assert body['meta']['total'] == body['meta']['total_pages'] == len(targets)
        ids.append(body['data']['items'][0][kind+'_id'])
    assert ids == sorted(targets,reverse=True)
    with engine.begin() as conn:
        conn.execute(text(f"UPDATE {table} SET created_at='2026-02-01 00:00:00' WHERE user_id=:uid AND {kind}_id=:id"),
                     dict(uid=users[0],id=targets[0]))
    assert call(engagement,'GET',f'me/favorites?type={kind}&page_size=1')['data']['items'][0][kind+'_id'] == targets[0]
    assert call(engagement,'GET',f'me/favorites?type={kind}&page=100')['data']['items'] == []
    assert not any('note_favorite' in s or 'note_like' in s for s in engagement[7])
    body = call(engagement,'GET','me/favorites?type=note')
    assert body['data']['items'] == [] and body['meta']['total_pages'] == body['meta']['total'] == 0


def test_personalization_all_catalog_paths_and_no_n_plus_one(engagement):
    _,engine,users,rs,ds,_,prefix,statements = engagement
    call(engagement,'POST',f'dishes/{ds[0]}/rating',json={'score':4.5})
    call(engagement,'POST',f'dishes/{ds[0]}/favorite')
    call(engagement,'POST',f'restaurants/{rs[0]}/favorite')
    for who in [None,0,1]:
        expected = who == 0
        detail = call(engagement,'GET',f'dishes/{ds[0]}',who=who)['data']
        assert detail['is_favorited'] is expected
        assert detail['my_score'] == (4.5 if expected else None)
        assert 'is_favorited' not in detail['restaurant']
        for channel in ['recommend','nearby','latest','cheap']:
            items = call(engagement,'GET',f'dishes?channel={channel}',who=who)['data']['items']
            own = next(x for x in items if x['dish_id']==ds[0])
            assert own['is_favorited'] is expected and own['my_score']==(4.5 if expected else None)
        detail = call(engagement,'GET',f'restaurants/{rs[0]}',who=who)['data']
        assert detail['restaurant']['is_favorited'] is expected
        assert detail['dishes'][0]['is_favorited'] is expected
        items = call(engagement,'GET','restaurants',who=who)['data']['items']
        assert next(x for x in items if x['restaurant_id']==rs[0])['is_favorited'] is expected
        body = call(engagement,'GET',f'search?q={prefix}',who=who)['data']
        assert next(x for x in body['dishes'] if x['dish_id']==ds[0])['is_favorited'] is expected
        assert next(x for x in body['restaurants'] if x['restaurant_id']==rs[0])['is_favorited'] is expected
        statements.clear()
        call(engagement,'GET','dishes?channel=latest&page_size=1',who=who)
        small = len(statements)
        statements.clear()
        call(engagement,'GET','dishes?channel=latest&page_size=100',who=who)
        assert len(statements) == small == (2 if who is None else 3)


@pytest.mark.parametrize('path',['me/favorites','me/favorites?type=invalid','me/favorites?type=dish&page=0',
                                'me/favorites?type=dish&page_size=101','me/favorites?type=dish&page_size=0'])
def test_list_validation(engagement,path):
    call(engagement,'GET',path,expected=400)


def test_favorite_body_cannot_forge_identity(engagement):
    target = engagement[4][0]
    for method in ['POST','DELETE']:
        call(engagement,method,f'dishes/{target}/favorite',json={'user_id':engagement[2][1]},expected=400)


@pytest.mark.parametrize('mode',['missing','invalid','expired','disabled','admin'])
def test_auth_boundaries_on_writes_and_optional_catalog(engagement,mode):
    client,engine,users,rs,ds,headers,*_ = engagement
    auth = headers[0]
    expected,code = 401,'AUTH_INVALID'
    if mode == 'missing':
        auth,code = {},'AUTH_REQUIRED'
    elif mode == 'invalid':
        auth = {'Authorization':'Bearer garbage'}
    elif mode == 'expired':
        token = jwt.encode({**claims_now(),'sub':str(users[0]),'iat':1,'exp':604801},KEY,algorithm='HS256')
        auth,code = {'Authorization':'Bearer '+token},'AUTH_EXPIRED'
    elif mode == 'disabled':
        with engine.begin() as conn:
            conn.execute(text("UPDATE app_user SET status='disabled' WHERE user_id=:id"),dict(id=users[0]))
        expected,code = 403,'ACCOUNT_DISABLED'
    elif mode == 'admin':
        auth,expected,code = {'Authorization':'Bearer adm_synthetic'},403,'FORBIDDEN'
    paths = [('POST',f'dishes/{ds[0]}/rating',{'score':4}),('POST',f'dishes/{ds[0]}/favorite',None),
             ('DELETE',f'dishes/{ds[0]}/favorite',None),('POST',f'restaurants/{rs[0]}/favorite',None),
             ('DELETE',f'restaurants/{rs[0]}/favorite',None),('GET','me/favorites?type=note',None)]
    if mode != 'missing':
        paths += [('GET',path,None) for path in ['dishes',f'dishes/{ds[0]}','restaurants',f'restaurants/{rs[0]}','search?q=test']]
    for method,path,payload in paths:
        response = client.request(method,'/api/'+path,headers=auth,json=payload)
        assert response.status_code == expected,response.text
        assert response.json()['error']['code'] == code and response.json()['request_id']


write_cases = pytest.mark.parametrize('method,kind,table', [
    ('POST', 'rating', 'dish_rating'),
    ('POST', 'dish', 'dish_favorite'),
    ('DELETE', 'dish', 'dish_favorite'),
    ('POST', 'restaurant', 'favorite'),
    ('DELETE', 'restaurant', 'favorite'),
])


@write_cases
@pytest.mark.parametrize('order', ['disabled_first', 'role_changed_first', 'write_first'])
def test_identity_transition_during_write(engagement, monkeypatch, wait_for_identity_lock,
                                          method, kind, table, order):
    client, engine, users, rs, ds, headers, _, statements = engagement
    uid = users[0]
    target = rs[0] if kind == 'restaurant' else ds[0]
    path = (f'dishes/{target}/rating' if kind == 'rating'
            else f'{plural(kind)}/{target}/favorite')
    if method == 'DELETE':
        call(engagement, 'POST', path)
    statements.clear()
    paused, release = Event(), Event()
    writer_id = None
    write_first = order == 'write_first'
    # Pause the real request after JWT auth, before either the identity or target read.
    step = 'require_target' if write_first else 'require_user'
    original = getattr(EngagementRepository, step)

    def pause(self, *args, **kwargs):
        nonlocal writer_id
        writer_id = self.session.scalar(text('SELECT CONNECTION_ID()'))
        paused.set()
        assert release.wait(15)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(EngagementRepository, step, pause)
    role_change = order == 'role_changed_first'
    status, role = ('active', 'admin') if role_change else ('disabled', 'user')

    def transition():
        with engine.begin() as conn:
            assert conn.scalar(text('SELECT CONNECTION_ID()')) != writer_id
            conn.execute(text('UPDATE app_user SET status=:status, role=:role WHERE user_id=:uid'),
                         dict(status=status, role=role, uid=uid))

    with ThreadPoolExecutor(max_workers=2) as pool:
        request = pool.submit(client.request, method, '/api/' + path, headers=headers[0],
                              json={'score': 4} if kind == 'rating' else {})
        try:
            assert paused.wait(10)
            change = pool.submit(transition)
            if write_first:
                # No target lock or FK write exists yet: the identity read alone must block UPDATE.
                wait_for_identity_lock(engine, writer_id, change)
            else:
                change.result(timeout=10)
        finally:
            release.set()
        response = request.result(timeout=10)
        change.result(timeout=10)

    identity_locks = [sql for sql in statements if 'FROM app_user' in sql
                      and ('LOCK IN SHARE MODE' in sql or 'FOR SHARE' in sql)]
    assert len(identity_locks) == 1
    if write_first:
        assert response.status_code == 200, response.text
        expected_count = int(method == 'POST')
    else:
        assert response.status_code == 403, response.text
        assert response.json()['error']['code'] == ('FORBIDDEN' if role_change else 'ACCOUNT_DISABLED')
        assert not any('FOR SHARE' in sql.upper() for sql in statements if 'app_user' not in sql)
        expected_count = int(method == 'DELETE')  # The favorite must survive a refused removal.
    with engine.connect() as conn:
        params = dict(uid=uid)
        assert conn.execute(text('SELECT status,role FROM app_user WHERE user_id=:uid'), params).one() == (status, role)
        assert conn.scalar(text(f'SELECT COUNT(*) FROM {table} WHERE user_id=:uid'), params) == expected_count
        if kind == 'rating' and write_first:
            assert conn.scalar(text('SELECT score FROM dish_rating WHERE user_id=:uid'), params) == 4


@pytest.mark.parametrize('kind',['rating','dish','restaurant'])
def test_concurrent_duplicate_writes(engagement,monkeypatch,kind):
    client,engine,users,rs,ds,headers,*_ = engagement
    barrier = Barrier(2)
    original = EngagementRepository.require_target
    def synchronized(self,*args,**kwargs):
        original(self,*args,**kwargs)
        barrier.wait(timeout=10)
    monkeypatch.setattr(EngagementRepository,'require_target',synchronized)
    path = f'dishes/{ds[0]}/rating' if kind=='rating' else f'{plural(kind)}/{ds[0] if kind=="dish" else rs[0]}/favorite'
    def worker(score):
        with TestClient(app,raise_server_exceptions=False) as concurrent_client:
            return concurrent_client.post('/api/'+path,headers=headers[0],json={'score':score} if kind=='rating' else {})
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(worker,[1.25,4.5]))
    assert all(r.status_code==200 for r in responses),[r.text for r in responses]
    table = {'rating':'dish_rating','dish':'dish_favorite','restaurant':'favorite'}[kind]
    with engine.connect() as conn:
        assert conn.scalar(text(f'SELECT COUNT(*) FROM {table} WHERE user_id=:id'),dict(id=users[0])) == 1


@write_cases
def test_commit_failure_rolls_back_and_never_returns_success(engagement,monkeypatch,method,kind,table):
    client,engine,users,rs,ds,headers,*_ = engagement
    target = rs[0] if kind == 'restaurant' else ds[0]
    path = (f'dishes/{target}/rating' if kind == 'rating'
            else f'{plural(kind)}/{target}/favorite')
    if method == 'DELETE':
        call(engagement, 'POST', path)
    def fail(self):
        raise RuntimeError('private database error')
    with monkeypatch.context() as patch:
        patch.setattr(Session,'commit',fail)
        response = client.request(method, '/api/' + path, headers=headers[0],
                                  json={'score': 4} if kind == 'rating' else {})
    assert response.status_code == 500 and 'private database error' not in response.text
    with engine.connect() as conn:
        assert conn.scalar(text(f'SELECT COUNT(*) FROM {table} WHERE user_id=:id'),
                           dict(id=users[0])) == int(method == 'DELETE')


def test_two_users_concurrent_ratings_are_independent(engagement,monkeypatch):
    _,engine,users,_,ds,headers,*_ = engagement
    barrier = Barrier(2)
    original = EngagementRepository.require_target
    def synchronized(self,*args,**kwargs):
        original(self,*args,**kwargs)
        barrier.wait(timeout=10)
    monkeypatch.setattr(EngagementRepository,'require_target',synchronized)
    def worker(index):
        with TestClient(app,raise_server_exceptions=False) as client:
            return client.post(f'/api/dishes/{ds[0]}/rating',headers=headers[index],json={'score':[1,5][index]})
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(worker,[0,1]))
    assert all(r.status_code==200 for r in responses)
    with engine.connect() as conn:
        rows = conn.execute(text('SELECT user_id,score FROM dish_rating WHERE dish_id=:id ORDER BY user_id'),dict(id=ds[0])).all()
        assert [(r.user_id,float(r.score)) for r in rows] == [(users[0],1),(users[1],5)]
