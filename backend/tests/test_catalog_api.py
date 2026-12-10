"""Real MySQL API tests. Fixtures use a transaction and never commit or issue DDL."""
import os
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, text
from sqlalchemy.orm import Session

from app.core.geo import fixed_distance
from app.db.session import get_db, get_engine
from app.main import app

pytestmark = pytest.mark.skipif(os.getenv('RUN_DB_INTEGRATION') != '1',
                                reason='requires isolated MySQL 8.0.46')


@pytest.fixture
def catalog():
    engine = get_engine()
    before = inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT VERSION()')).startswith('8.0.46')
        transaction = connection.begin_nested()
        session = Session(bind=connection, join_transaction_mode='create_savepoint')
        prefix = 'be02_' + uuid4().hex[:12]

        def insert(table, **values):
            columns = ','.join(values)
            binds = ','.join(':'+key for key in values)
            return session.execute(text(f'INSERT INTO {table} ({columns}) VALUES ({binds})'), values).lastrowid

        cats = [insert('category', category_name=prefix + suffix, status=status, sort_order=order)
                for suffix, status, order in [('match', 'active', -2), ('other', 'active', -2), ('hidden', 'offline', -3)]]
        rs = [insert('restaurant', name=prefix + suffix, address='test', latitude=lat,
                     longitude=113.959910, status=status, description=prefix+'description')
              for suffix, lat, status in [('match',22.799534,'active'), ('far',32.799534,'active'),
                                         ('tie',22.799534,'active'), ('hidden',22.799534,'offline')]]
        ds = []
        # Four score branches, price NULL, offline parents and categories.
        for index, (ri, ci, initial, price, status) in enumerate([
            (0,0,4,10,'active'), (1,0,None,5,'active'), (0,1,4,None,'active'),
            (2,1,None,5,'active'), (0,0,5,1,'offline'), (3,0,5,1,'active'),
            (0,2,None,2,'active')]):
            ds.append(insert('dish', restaurant_id=rs[ri], category_id=cats[ci],
                             dish_name=prefix + ('match' if index==0 else f'dish{index}'),
                             initial_score=initial, price=price, status=status,
                             description=prefix+'description', created_at='2026-01-01 00:00:00'))
        users = [insert('app_user', nickname=prefix) for _ in range(2)]
        for di, ui, score in [(0,0,5), (0,1,3), (1,0,5)]:
            insert('dish_rating', dish_id=ds[di], user_id=users[ui], score=score)
        session.flush()
        app.dependency_overrides[get_db] = lambda: session
        statements = []

        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(engine, 'before_cursor_execute', capture)
        try:
            with TestClient(app) as client:
                yield client, prefix, cats, rs, ds, insert, statements
        finally:
            event.remove(engine, 'before_cursor_execute', capture)
            app.dependency_overrides.clear()
            session.close()
            transaction.rollback()
    assert inspect(engine).get_table_names() == before


def get(client, path, **params):
    response = client.get('/api/'+path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_six_endpoints_and_scores(catalog):
    client, prefix, cats, rs, ds, _, statements = catalog
    categories = get(client, 'categories')['data']['items']
    assert [x['category_id'] for x in categories if x['category_id'] in cats] == cats[:2]
    assert all(set(x) == {'category_id','category_name','description','sort_order'} for x in categories)
    for index, average, count, score in [(0,4,2,4), (1,5,1,5), (2,None,0,4), (3,None,0,None)]:
        data = get(client, f'dishes/{ds[index]}')['data']
        assert data['user_score_average'] == average
        assert data['user_rating_count'] == count
        assert data['rating_score'] == score
        assert data['my_score'] is None and data['is_favorited'] is False
        assert data['restaurant']['distance_m'] == pytest.approx(fixed_distance(data['restaurant']['latitude'], data['restaurant']['longitude']))
        assert set(data) == {'dish_id','dish_name','description','price','image_path','initial_score',
                             'user_score_average','user_rating_count','rating_score','my_score','is_favorited','category','restaurant'}
    detail = get(client, f'restaurants/{rs[0]}')['data']
    assert [x['dish_id'] for x in detail['dishes']] == [ds[0],ds[2],ds[6]]
    assert detail['restaurant']['distance_m'] == 0
    assert 'status' not in detail['restaurant']
    restaurants = get(client, 'restaurants', page_size=100)
    items = restaurants['data']['items']
    assert items == sorted(items, key=lambda r:(r['distance_m'],r['restaurant_id']))
    assert rs[1] in [x['restaurant_id'] for x in items]  # no radius cutoff
    assert rs[3] not in [x['restaurant_id'] for x in items]
    found = get(client, 'search', q=prefix+'match')
    assert [x['dish_id'] for x in found['data']['dishes']] == [ds[1], ds[0]]
    assert found['meta']['dish_total'] == 2
    assert found['meta']['restaurant_total'] == 1
    assert all(s.lstrip().upper().startswith('SELECT') for s in statements)


def test_channels_filters_and_pagination(catalog):
    client, prefix, cats, rs, ds, _, statements = catalog
    for channel, expected in [('nearby',[ds[0],ds[2],ds[3],ds[6],ds[1]]),
                               ('latest',[ds[6],ds[3],ds[2],ds[1],ds[0]]),
                               ('cheap',[ds[6],ds[1],ds[3],ds[0],ds[2]])]:
        items = get(client, 'dishes', channel=channel, page_size=100)['data']['items']
        assert [x['dish_id'] for x in items if x['dish_id'] in ds] == expected
        filtered = get(client, 'dishes', channel=channel, category_id=cats[0], page_size=1)
        assert filtered['meta']['total'] == 2 and filtered['meta']['total_pages'] == 2
        second = get(client, 'dishes', channel=channel, category_id=cats[0], page=2,page_size=1)
        assert filtered['data']['items'][0]['dish_id'] != second['data']['items'][0]['dish_id']
        assert get(client,'dishes',channel=channel,category_id=cats[2])['meta']['total'] == 0
    empty = get(client,'dishes',channel='latest',category_id=4294967295,page=100)
    assert empty['meta']['total_pages'] == 0 and empty['data']['items'] == []
    recommendation = get(client,'dishes')
    assert 'meta' not in recommendation
    items = recommendation['data']['items']
    assert len(items) <= 30
    assert items == sorted(items, key=lambda x:(x['rating_score'] is None,-(x['rating_score'] or 0),-x['user_rating_count'],x['dish_id']))
    assert all(x['dish_id'] not in ds[4:6] for x in items)
    # Aggregate queries are bounded independently of number of dishes.
    statements.clear()
    get(client,'dishes',channel='latest',page_size=100)
    assert len(statements) == 2


@pytest.mark.parametrize('index', [4,5])
def test_invisible_dishes(catalog,index):
    client, _, _, rs, ds, *_ = catalog
    for path in [f'dishes/{ds[index]}',f'dishes/{2**63-1}',f'restaurants/{rs[3]}',f'restaurants/{2**63-1}']:
        response = client.get('/api/'+path)
        assert response.status_code == 404
        assert response.json()['error']['code'] == 'NOT_FOUND'
        assert response.json()['request_id']


def test_search_boundaries_literals_and_scope(catalog):
    client, prefix, cats, rs, ds, insert, _ = catalog
    for suffix in ['%','_','!',"' OR 1=1 --",'Case']:
        name = prefix+suffix
        di = insert('dish',dish_name=name,restaurant_id=rs[0],category_id=cats[1])
        body = get(client,'search',q=' '+name.lower()+' ')
        assert [x['dish_id'] for x in body['data']['dishes']] == [di]
    assert get(client,'search',q=prefix+'description')['meta']['dish_total'] == 0
    assert get(client,'search',q=prefix+'far')['meta']['dish_total'] == 0
    assert get(client,'search',q=prefix+'hidden')['meta']['dish_total'] == 0
    body = get(client,'search',q=prefix,page_size=1,page=2)
    assert len(body['data']['dishes']) == len(body['data']['restaurants']) == 1
    body = get(client,'search',q=prefix,page=100)
    assert body['data'] == {'dishes':[],'restaurants':[]}
    assert get(client,'search',q='x'*50)['meta']['dish_total'] == 0


def test_recommend_limit_and_unrounded_scores(catalog):
    client, prefix, cats, rs, ds, insert, _ = catalog
    low = insert('dish',dish_name=prefix+'low',restaurant_id=rs[0],category_id=cats[0],initial_score=4)
    high = insert('dish',dish_name=prefix+'high',restaurant_id=rs[0],category_id=cats[0],initial_score=4)
    user = insert('app_user',nickname=prefix)
    insert('dish_rating',dish_id=low,user_id=user,score=Decimal('4.01'))
    insert('dish_rating',dish_id=high,user_id=user,score=Decimal('4.02'))
    items = get(client,'dishes')['data']['items']
    ids = [x['dish_id'] for x in items]
    if len(items) < 30:
        assert ids.index(high) < ids.index(low)
        assert set(ds[:4]+[ds[6],low,high]).issubset(ids)
    for index in range(35):
        insert('dish',dish_name=prefix+str(index),restaurant_id=rs[0],category_id=cats[0])
    assert len(get(client,'dishes')['data']['items']) == 30


def test_rating_count_and_id_tiebreak(catalog):
    client, prefix, cats, rs, ds, insert, _ = catalog
    first = insert('dish',dish_name=prefix+'tie1',restaurant_id=rs[0],category_id=cats[0],initial_score=4)
    second = insert('dish',dish_name=prefix+'tie2',restaurant_id=rs[0],category_id=cats[0],initial_score=4)
    rated = insert('dish',dish_name=prefix+'tie3',restaurant_id=rs[0],category_id=cats[0],initial_score=4)
    user = insert('app_user',nickname=prefix)
    insert('dish_rating',dish_id=rated,user_id=user,score=4)
    items = get(client,'dishes')['data']['items']
    assert [x['dish_id'] for x in items if x['dish_id'] in (first,second,rated)] == [rated,first,second]
