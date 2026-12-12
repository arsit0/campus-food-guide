from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from threading import Event, current_thread

import jwt
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import issue_token
from app.main import app
from app.repositories.submission_repository import SubmissionRepository
from app.services.submission_service import SubmissionService
from app.services.storage_service import LocalStorageService
from test_admin_auth_api import admin_db, bearer, error, pytestmark
from test_admin_management_api import management
from test_auth_unit import KEY
from test_upload_unit import image_bytes

RESTAURANT_FIELDS=set('submission_id user_id name address latitude longitude location_source location_accuracy_m location_note description cover_image_path status reviewer_id review_note reviewed_at approved_restaurant_id created_at updated_at'.split())
DISH_FIELDS=set('submission_id user_id restaurant_id category_id dish_name description price image_path status reviewer_id review_note reviewed_at approved_dish_id created_at updated_at'.split())
ITEM_FIELDS=set('type submission_id status review_note created_at reviewed_at submission'.split())


@pytest.fixture
def submissions(management):
    admin,admin_token,rs,ds,cats=management
    client,engine,m,admin_id,name,uid,*_=admin
    settings=app.dependency_overrides[get_settings]()
    with Session(engine) as session:
        other=m['app_user'](nickname=name+'_be06',role='user',status='active')
        session.add(other); session.commit(); other_id=other.user_id
    f=SimpleNamespace(client=client,engine=engine,m=m,uid=uid,other_id=other_id,admin_id=admin_id,
        admin_token=admin_token,rs=rs,ds=ds,cats=cats,settings=settings,sql=admin[7],name='be06_'+name)
    f.token=issue_token(uid,settings)[0]; f.other_token=issue_token(other_id,settings)[0]
    try:
        yield f
    finally:
        with engine.begin() as conn:
            for table in ('dish_submission','restaurant_submission'):
                model=m[table]
                conn.execute(model.__table__.delete().where(model.user_id.in_([uid,other_id])))
            conn.execute(m['app_user'].__table__.delete().where(m['app_user'].user_id==other_id))


def body(f,kind,**changes):
    base=({'name':f.name,'address':'synthetic address'} if kind=='restaurant' else
          {'restaurant_id':f.rs[0],'category_id':f.cats[0],'dish_name':f.name})
    return base|changes


def submit(f,kind,*,payload=None,token=None,status=200):
    response=f.client.post('/api/submissions/'+('restaurants' if kind=='restaurant' else 'dishes'),headers=bearer(token or f.token),
                           json=body(f,kind) if payload is None else payload)
    assert response.status_code==status,response.text
    return response


def upload(f,kind,token=None,purpose=None):
    purpose=purpose or ('restaurant_cover' if kind=='restaurant' else 'dish_image')
    response=f.client.post('/api/uploads/images',headers=bearer(token or f.token),data={'purpose':purpose},
                           files={'file':('synthetic.png',image_bytes(),'image/png')})
    assert response.status_code==200,response.text
    return response.json()['data']['image_path']


def image_field(kind): return 'cover_image_path' if kind=='restaurant' else 'image_path'


def stored(f): return LocalStorageService(f.settings)


def count(f,kind):
    model=f.m[kind+'_submission']
    with Session(f.engine) as session:
        return session.scalar(select(func.count()).select_from(model).where(model.user_id==f.uid))


def mine(f,**params):
    response=f.client.get('/api/me/submissions',headers=bearer(f.token),params=params)
    assert response.status_code==200,response.text
    return response.json()


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('with_image',[False,True])
def test_create_pending_and_full_mine_without_formal_changes(submissions,kind,with_image):
    f=submissions
    with Session(f.engine) as session:
        formal={table:session.scalar(select(func.count()).select_from(f.m[table])) for table in ('restaurant','dish','dish_rating','favorite')}
    path=upload(f,kind) if with_image else None
    payload=body(f,kind,description=None,**{image_field(kind):path})
    if kind=='dish': payload['price']=99999999.99
    data=submit(f,kind,payload=payload).json()['data']
    assert set(data)=={'submission_id','status','created_at'} and data['status']=='pending'
    assert type(data['submission_id']) is int and data['created_at'].endswith('Z')
    listing=mine(f)
    assert listing['meta']==dict(page=1,page_size=20,total=1,total_pages=1)
    item=listing['data']['items'][0]; full=item['submission']
    assert set(item)==ITEM_FIELDS and item['type']==kind
    assert set(full)==(RESTAURANT_FIELDS if kind=='restaurant' else DISH_FIELDS)
    assert full['user_id']==f.uid and full[image_field(kind)]==path
    for key in ('submission_id','status','created_at','review_note','reviewed_at'): assert item[key]==full[key]
    for key in ('reviewer_id','review_note','reviewed_at','approved_'+kind+'_id'): assert full[key] is None
    if kind=='restaurant':
        for key in ('latitude','longitude','location_source','location_accuracy_m','location_note'): assert full[key] is None
    else: assert full['price']==99999999.99 and type(full['price']) is float
    assert full['created_at']==data['created_at'] and full['updated_at'].endswith('Z')
    if path: assert stored(f).read_manifest(path)[2]['status']=='attached'
    with Session(f.engine) as session:
        assert formal=={table:session.scalar(select(func.count()).select_from(f.m[table])) for table in formal}
    assert f.name not in f.client.get('/api/search',params={'q':f.name}).text
    assert f.name not in f.client.get('/api/restaurants').text
    assert f.name not in f.client.get('/api/dishes').text
    assert 'openid' not in listing['data'] and 'password_hash' not in str(listing) and f.token not in str(listing)


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('variant',['missing','blank','type','too_long','user_id','status','reviewer_id','review_note','approved_id','created_at','coordinates','bad_price'])
def test_request_validation_cannot_inject_identity_or_review(submissions,kind,variant):
    f=submissions; payload=body(f,kind)
    name='name' if kind=='restaurant' else 'dish_name'
    if variant=='missing': payload.pop(name)
    if variant=='blank': payload[name]='  '
    if variant=='type': payload[name]=5
    if variant=='too_long': payload[name]='中'*101
    if variant in ('user_id','status','reviewer_id','review_note','created_at'):
        payload[variant]={'user_id':f.other_id,'status':'approved','reviewer_id':f.admin_id,'review_note':'fake','created_at':'2026-01-01'}[variant]
    if variant=='approved_id': payload['approved_'+kind+'_id']=1
    if variant=='coordinates': payload.update(latitude=22,longitude=113)
    if variant=='bad_price': payload['price']=True if kind=='dish' else 10
    error(submit(f,kind,payload=payload,status=400),400,'VALIDATION_ERROR')
    assert count(f,kind)==0


@pytest.mark.parametrize('state',['missing','invalid','expired','admin','disabled','role'])
def test_authentication_enforced_on_three_routes(submissions,state):
    f=submissions; headers=bearer(f.token); status,code=401,'AUTH_INVALID'
    if state=='missing': headers={}; code='AUTH_REQUIRED'
    if state=='invalid': headers=bearer('forged')
    if state=='expired':
        claims=jwt.decode(f.token,KEY,algorithms=['HS256'],options={'verify_signature':False})
        claims['iat']-=604801; claims['exp']-=604801
        headers=bearer(jwt.encode(claims,KEY,algorithm='HS256')); code='AUTH_EXPIRED'
    if state=='admin': headers=bearer(f.admin_token); status,code=403,'FORBIDDEN'
    if state in ('disabled','role'):
        with f.engine.begin() as conn:
            conn.execute(update(f.m['app_user']).where(f.m['app_user'].user_id==f.uid).values(**(
                {'status':'disabled'} if state=='disabled' else {'role':'admin'})))
        status,code=403,'ACCOUNT_DISABLED' if state=='disabled' else 'FORBIDDEN'
    for kind in ('restaurant','dish'):
        error(f.client.post('/api/submissions/'+('restaurants' if kind=='restaurant' else 'dishes'),headers=headers,json=body(f,kind)),status,code)
        assert count(f,kind)==0
    error(f.client.get('/api/me/submissions',headers=headers),status,code)


def test_user_isolation_and_client_query_cannot_change_owner(submissions):
    f=submissions
    for kind in ('restaurant','dish'):
        submit(f,kind)
        submit(f,kind,token=f.other_token)
    assert mine(f,user_id=f.other_id)['meta']['total']==2
    assert all(item['submission']['user_id']==f.uid for item in mine(f)['data']['items'])
    response=f.client.get('/api/me/submissions',headers=bearer(f.other_token))
    assert response.status_code==200 and response.json()['meta']['total']==2
    assert all(item['submission']['user_id']==f.other_id for item in response.json()['data']['items'])


@pytest.mark.parametrize('field,case',[('restaurant_id','missing'),('restaurant_id','offline'),
    ('category_id','missing'),('category_id','offline')])
def test_dish_references_must_exist_and_be_active(submissions,field,case):
    f=submissions
    value=(18446744073709551615 if field=='restaurant_id' else 4294967295) if case=='missing' else (f.rs[1] if field=='restaurant_id' else f.cats[1])
    response=submit(f,'dish',payload=body(f,'dish',**{field:value}),status=400)
    assert error(response,400,'VALIDATION_ERROR')['details']=={'field':field}
    assert count(f,'dish')==0


@pytest.mark.parametrize('query',[{'type':'note'},{'type':''},{'page':0},{'page':-1},{'page':'x'},
    {'page_size':0},{'page_size':101},{'page_size':'x'}])
def test_pagination_validation(submissions,query):
    error(submissions.client.get('/api/me/submissions',headers=bearer(submissions.token),params=query),400,'VALIDATION_ERROR')


def test_empty_and_huge_page_boundaries(submissions):
    f=submissions
    assert mine(f)['meta']==dict(page=1,page_size=20,total=0,total_pages=0)
    submit(f,'restaurant')
    page=10**50
    result=mine(f,page=page,page_size=100)
    assert result['data']['items']==[] and result['meta']==dict(page=page,page_size=100,total=1,total_pages=1)


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_database_text_boundaries_and_nullable_fields(submissions,kind):
    f=submissions
    values={'description':'中'*21845,image_field(kind):None}
    if kind=='restaurant': values.update(name='中'*100,address='址'*255)
    else: values.update(dish_name='菜'*100,price=0)
    submit(f,kind,payload=body(f,kind,**values))
    full=mine(f)['data']['items'][0]['submission']
    assert all(full[key]==value for key,value in values.items())


def seed_ordered_history(f):
    with Session(f.engine) as session:
        start=max(session.scalar(select(func.coalesce(func.max(f.m[k+'_submission'].submission_id),0)))
                  for k in ('restaurant','dish'))+100
        for kind in ('restaurant','dish'):
            for index,second in enumerate([0,3,3,1]):
                when=datetime(2026,12,10,12,0,second)
                values=body(f,kind)
                values.update(description=None if index==0 else 'history',
                    **{image_field(kind):None})
                if kind=='dish': values['price']=12.34
                else: values.update(latitude=22.1234567,longitude=113.1234567,location_accuracy_m=1.25,
                                    location_source='synthetic',location_note=None)
                if index==1: values['approved_'+kind+'_id']=f.rs[2] if kind=='restaurant' else f.ds[2]
                session.add(f.m[kind+'_submission'](**values,submission_id=start+index,user_id=f.uid,
                    status=['pending','approved','rejected','pending'][index],
                    review_note='reason' if index==2 else None,
                    reviewed_at=when if index in (1,2) else None,reviewer_id=f.admin_id if index in (1,2) else None,
                    created_at=when,updated_at=when))
        session.commit()
    return start


def test_global_merge_pagination_equal_ids_ties_and_history(submissions):
    f=submissions; start=seed_ordered_history(f)
    # History remains visible even after the associated official objects go offline.
    with f.engine.begin() as conn:
        conn.execute(update(f.m['restaurant']).where(f.m['restaurant'].restaurant_id==f.rs[0]).values(status='offline'))
        conn.execute(update(f.m['category']).where(f.m['category'].category_id==f.cats[0]).values(status='offline'))
        conn.execute(update(f.m['restaurant']).where(f.m['restaurant'].restaurant_id==f.rs[2]).values(status='offline'))
        conn.execute(update(f.m['dish']).where(f.m['dish'].dish_id==f.ds[2]).values(status='offline'))
    expected=[('restaurant',start+2),('restaurant',start+1),('dish',start+2),('dish',start+1),
              ('restaurant',start+3),('dish',start+3),('restaurant',start),('dish',start)]
    merged=[]
    for page in (1,2,3):
        result=mine(f,page=page,page_size=3)
        assert result['meta']==dict(page=page,page_size=3,total=8,total_pages=3)
        merged.extend(result['data']['items'])
    assert [(item['type'],item['submission_id']) for item in merged]==expected
    assert len({(item['type'],item['submission_id']) for item in merged})==8
    for item in merged:
        full=item['submission']
        assert set(item)==ITEM_FIELDS
        assert set(full)==(RESTAURANT_FIELDS if item['type']=='restaurant' else DISH_FIELDS)
        for field in ('submission_id','status','review_note','reviewed_at','created_at'): assert item[field]==full[field]
        assert full['user_id']==f.uid and type(full['submission_id']) is int
        if item['type']=='restaurant': assert full['latitude']==22.1234567 and full['location_accuracy_m']==1.25
        else: assert full['price']==12.34
        assert item['created_at'].endswith('Z') and (item['reviewed_at'] is None or item['reviewed_at'].endswith('Z'))
        if item['status']=='approved': assert full['approved_'+item['type']+'_id']==(f.rs[2] if item['type']=='restaurant' else f.ds[2])
    for kind in ('restaurant','dish'):
        result=mine(f,type=kind,page_size=2)
        assert result['meta']['total']==4 and result['meta']['total_pages']==2
        assert [i['submission_id'] for i in result['data']['items']]==[start+2,start+1]
        assert all(item['type']==kind for item in result['data']['items'])
    assert mine(f,page=4,page_size=3)['data']['items']==[]


def test_my_submissions_uses_bounded_batch_queries_and_one_snapshot(submissions,monkeypatch):
    f=submissions; start=seed_ordered_history(f)
    for size in (1,100):
        f.sql.clear()
        mine(f,page_size=size)
        selects=[sql for sql in f.sql if sql.lstrip().upper().startswith('SELECT ')]
        assert len(selects)<=5  # auth + count + page keys + at most two detail batches
    original=SubmissionRepository.read_records; injected=False
    def changed_between_keys_and_details(self,kind,user_id,ids):
        nonlocal injected
        if not injected:
            injected=True
            with f.engine.begin() as conn:
                conn.execute(update(f.m['restaurant_submission']).where(
                    f.m['restaurant_submission'].submission_id==start+2).values(review_note='later change'))
                conn.execute(f.m['restaurant_submission'].__table__.insert().values(
                    user_id=f.uid,name='later insert',address='test',status='pending'))
        return original(self,kind,user_id,ids)
    with monkeypatch.context() as patch:
        patch.setattr(SubmissionRepository,'read_records',changed_between_keys_and_details)
        result=mine(f,page_size=100)
    assert injected and result['meta']['total']==len(result['data']['items'])==8
    item=next(i for i in result['data']['items'] if i['type']=='restaurant' and i['submission_id']==start+2)
    assert item['review_note']==item['submission']['review_note']=='reason'
    assert mine(f,page_size=100)['meta']['total']==9


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_rejected_resubmission_creates_new_record_and_retains_history(submissions,kind):
    f=submissions
    first_path=upload(f,kind)
    first=submit(f,kind,payload=body(f,kind,**{image_field(kind):first_path})).json()['data']['submission_id']
    model=f.m[kind+'_submission']
    with Session(f.engine) as session:
        row=session.get(model,first)
        row.status='rejected'; row.review_note='synthetic rejection'; row.reviewer_id=f.admin_id
        row.reviewed_at=datetime(2026,12,12,1)
        session.commit()
    error(submit(f,kind,payload=body(f,kind,**{image_field(kind):first_path}),status=400),400,'VALIDATION_ERROR')
    second_path=upload(f,kind)
    second=submit(f,kind,payload=body(f,kind,**{image_field(kind):second_path})).json()['data']['submission_id']
    assert first!=second and count(f,kind)==2
    records={item['submission_id']:item['submission'] for item in mine(f)['data']['items']}
    assert records[first]['status']=='rejected' and records[first]['review_note']=='synthetic rejection'
    assert records[first][image_field(kind)]==first_path and records[second]['status']=='pending'
    assert records[second][image_field(kind)]==second_path and records[second]['review_note'] is None


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('with_image',[False,True])
@pytest.mark.parametrize('change',['disabled','role'])
def test_current_user_recheck_rejects_concurrent_identity_change(submissions,monkeypatch,kind,with_image,change):
    f=submissions; payload=body(f,kind)
    path=upload(f,kind) if with_image else None
    if path: payload[image_field(kind)]=path
    original=SubmissionRepository.require_user
    def change_after_auth(self,user_id):
        with f.engine.begin() as conn:
            conn.execute(update(f.m['app_user']).where(f.m['app_user'].user_id==user_id).values(**(
                {'status':'disabled'} if change=='disabled' else {'role':'admin'})))
        return original(self,user_id)
    with monkeypatch.context() as patch:
        patch.setattr(SubmissionRepository,'require_user',change_after_auth)
        response=submit(f,kind,payload=payload,status=403)
    error(response,403,'ACCOUNT_DISABLED' if change=='disabled' else 'FORBIDDEN')
    assert count(f,kind)==0
    if path: assert stored(f).read_manifest(path)[2]['status']=='temporary'


@pytest.mark.parametrize('with_image',[False,True])
@pytest.mark.parametrize('field',['restaurant_id','category_id'])
def test_current_read_rejects_reference_disabled_after_snapshot(submissions,monkeypatch,with_image,field):
    f=submissions; payload=body(f,'dish')
    path=upload(f,'dish') if with_image else None
    if path: payload['image_path']=path
    original=SubmissionRepository.require_active_reference
    def change_before_lock(self,key,value):
        if key==field:
            model=f.m['restaurant' if key=='restaurant_id' else 'category']
            query=select(model.status).where(getattr(model,key)==value)
            assert self.session.scalar(query)=='active'
            # With an image, lease scans can already hold shared locks on formal rows.
            # Change at the pre-lease boundary below instead in that case.
            if not with_image:
                with f.engine.begin() as conn:
                    conn.execute(update(model).where(getattr(model,key)==value).values(status='offline'))
                assert self.session.scalar(query)=='active'
        return original(self,key,value)
    lease=LocalStorageService.reference_lease
    @contextmanager
    def change_before_lease(self,*args,**kwargs):
        model=f.m['restaurant' if field=='restaurant_id' else 'category']
        query=select(model.status).where(getattr(model,field)==payload[field])
        assert kwargs['session'].scalar(query)=='active'
        with f.engine.begin() as conn:
            conn.execute(update(model).where(getattr(model,field)==payload[field]).values(status='offline'))
        assert kwargs['session'].scalar(query)=='active'
        with lease(self,*args,**kwargs): yield
    with monkeypatch.context() as patch:
        patch.setattr(SubmissionRepository,'require_active_reference',change_before_lock)
        if with_image: patch.setattr(LocalStorageService,'reference_lease',change_before_lease)
        error(submit(f,'dish',payload=payload,status=400),400,'VALIDATION_ERROR')
    assert count(f,'dish')==0
    if path: assert stored(f).read_manifest(path)[2]['status']=='temporary'


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('case',['other_user','admin','wrong_purpose','fake','missing_manifest','invalid_manifest',
    'missing_file','size','sha256','attached','limit'])
def test_image_reference_validation_and_no_orphan_submission(submissions,kind,case):
    f=submissions
    token=f.other_token if case=='other_user' else f.admin_token if case=='admin' else f.token
    purpose=('dish_image' if kind=='restaurant' else 'restaurant_cover') if case=='wrong_purpose' else None
    path=upload(f,kind,token=token,purpose=purpose)
    service=stored(f); image,meta=service.paths(path)
    if case=='fake': path='https://attacker.example/unsafe.png'
    if case=='missing_manifest': meta.unlink()
    if case=='invalid_manifest': meta.write_text('{}',encoding='utf-8')
    if case=='missing_file': image.unlink()
    if case=='size': image.write_bytes(image.read_bytes()+b'x')
    if case=='sha256':
        data=image.read_bytes(); image.write_bytes(bytes([data[0]^1])+data[1:])
    if case=='attached': service.mark_upload_attached(path)
    if case=='limit':
        from test_upload_unit import changed
        settings=changed(f.settings,upload_max_bytes=image.stat().st_size-1)
        app.dependency_overrides[get_settings]=lambda:settings
    before=meta.read_bytes() if meta.exists() else None
    status=403 if case in ('other_user','admin','wrong_purpose') else 400
    error(submit(f,kind,payload=body(f,kind,**{image_field(kind):path}),status=status),status,
          'FORBIDDEN' if status==403 else 'VALIDATION_ERROR')
    assert count(f,kind)==0 and (meta.read_bytes() if meta.exists() else None)==before


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('with_image',[False,True])
@pytest.mark.parametrize('stage',['flush','serialize','commit'])
def test_failure_rolls_back_before_releasing_lease(submissions,monkeypatch,kind,with_image,stage):
    f=submissions; path=upload(f,kind) if with_image else None
    payload=body(f,kind,**{image_field(kind):path})
    create,rollback,lease=SubmissionRepository.create,Session.rollback,LocalStorageService.reference_lease
    active=False; rollbacks=[]
    @contextmanager
    def tracked(self,*args,**kwargs):
        nonlocal active
        assert kwargs=={'session':kwargs['session']} and 'current_reference' not in kwargs
        with lease(self,*args,**kwargs):
            active=True
            try: yield
            finally: active=False
    def fail(*args,**kwargs): raise RuntimeError('synthetic submission transaction failure')
    def flushed(self,*args):
        create(self,*args)
        with Session(f.engine) as observer:
            model=f.m[kind+'_submission']
            assert observer.scalar(select(func.count()).select_from(model).where(model.user_id==f.uid))==0
        fail()
    def record_rollback(self):
        rollbacks.append(active); return rollback(self)
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'reference_lease',tracked)
        patch.setattr(Session,'rollback',record_rollback)
        if stage=='flush': patch.setattr(SubmissionRepository,'create',flushed)
        elif stage=='serialize': patch.setattr(SubmissionService,'created',staticmethod(fail))
        else: patch.setattr(Session,'commit',fail)
        error(submit(f,kind,payload=payload,status=500),500,'INTERNAL_ERROR')
    assert rollbacks and rollbacks[0]==with_image
    assert count(f,kind)==0
    if path: assert stored(f).read_manifest(path)[2]['status']=='temporary'


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_archive_failure_preserves_db_blocks_reuse_and_cleanup_repairs(submissions,monkeypatch,kind):
    f=submissions; path=upload(f,kind); payload=body(f,kind,**{image_field(kind):path})
    original=LocalStorageService.write_manifest
    def fail(self,destination,manifest):
        if manifest['status']=='attached': raise OSError('synthetic post-commit archive failure')
        return original(self,destination,manifest)
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'write_manifest',fail)
        error(submit(f,kind,payload=payload,status=500),500,'INTERNAL_ERROR')
    assert count(f,kind)==1 and stored(f).read_manifest(path)[2]['status']=='temporary'
    error(submit(f,kind,payload=payload,status=409),409,'CONFLICT')
    assert count(f,kind)==1
    assert mine(f)['data']['items'][0]['submission'][image_field(kind)]==path
    with Session(f.engine) as session:
        assert stored(f).cleanup(session,apply=True)==dict(candidates=0,deleted=0,repaired=1,errors=0)
    assert stored(f).read_manifest(path)[2]['status']=='attached'


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('reference_table',['restaurant','dish','restaurant_submission','dish_submission','community_note_image'])
def test_five_reference_current_reads_ignore_stale_snapshot(submissions,monkeypatch,kind,reference_table):
    f=submissions; path=upload(f,kind); extra=[]
    table,field=reference_table,('cover_image_path' if reference_table in ('restaurant','restaurant_submission') else 'image_path')
    lease=LocalStorageService.reference_lease
    @contextmanager
    def add_reference_after_snapshot(self,*args,**kwargs):
        assert set(kwargs)=={'session'}  # New records have no current_reference exclusion.
        session=kwargs['session']
        query=text(f'SELECT COUNT(*) FROM {table} WHERE {field}=:path')
        assert session.scalar(query,{'path':path})==0
        with f.engine.begin() as conn:
            def insert(name,pk,values):
                ident=conn.execute(text(f"INSERT INTO {name} ({','.join(values)}) VALUES ({','.join(':'+k for k in values)})"),values).lastrowid
                extra.append((name,pk,ident)); return ident
            if table in ('restaurant','dish'):
                model=f.m[table]; key=model.restaurant_id if table=='restaurant' else model.dish_id
                conn.execute(update(model).where(key==(f.rs[1] if table=='restaurant' else f.ds[1])).values(**{field:path}))
            elif table in ('restaurant_submission','dish_submission'):
                values=body(f,'restaurant' if table=='restaurant_submission' else 'dish')|{field:path,'user_id':f.uid}
                insert(table,'submission_id',values)
            else:
                note=insert('community_note','note_id',dict(user_id=f.uid,title='synthetic',content='test'))
                insert(table,'image_id',dict(note_id=note,image_path=path,sort_order=1))
        assert session.scalar(query,{'path':path})==0
        with lease(self,*args,**kwargs): yield
    try:
        with monkeypatch.context() as patch:
            patch.setattr(LocalStorageService,'reference_lease',add_reference_after_snapshot)
            error(submit(f,kind,payload=body(f,kind,**{image_field(kind):path}),status=409),409,'CONFLICT')
        assert count(f,kind)==(1 if reference_table==kind+'_submission' else 0)
        assert stored(f).read_manifest(path)[2]['status']=='temporary'
    finally:
        with f.engine.begin() as conn:
            for name,pk,ident in reversed(extra): conn.execute(text(f'DELETE FROM {name} WHERE {pk}=:id'),{'id':ident})


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_reference_query_failure_is_fail_closed(submissions,monkeypatch,kind):
    f=submissions; path=upload(f,kind); scalar=Session.scalar
    def invalid_query(self,statement,*args,**kwargs):
        if str(statement).startswith('SELECT 1 FROM restaurant WHERE cover_image_path=:path'):
            return scalar(self,text('SELECT be06_missing_column FROM restaurant LIMIT 1'))
        return scalar(self,statement,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Session,'scalar',invalid_query)
        response=submit(f,kind,payload=body(f,kind,**{image_field(kind):path}),status=500)
    error(response,500,'INTERNAL_ERROR')
    assert 'be06_missing_column' not in response.text and count(f,kind)==0
    assert stored(f).read_manifest(path)[2]['status']=='temporary'


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_file_lock_current_reads_commit_archive_and_concurrent_cleanup(submissions,monkeypatch,kind):
    f=submissions; path=upload(f,kind); service=stored(f)
    image,meta,manifest=service.read_manifest(path)
    manifest['uploaded_at']='2020-01-01T00:00:00Z'; service.write_manifest(meta,manifest)
    attempted,entered=Event(),Event(); trace=[]; request_session=None; future=None
    lease,locked,user,reference,create,created,commit,write=(LocalStorageService.reference_lease,
        LocalStorageService.locked,SubmissionRepository.require_user,SubmissionRepository.require_active_reference,
        SubmissionRepository.create,SubmissionService.created,Session.commit,LocalStorageService.write_manifest)
    in_lock=set()
    @contextmanager
    def tracked_lock(self):
        ident=current_thread().ident; cleanup=current_thread().name.startswith('be06-cleanup')
        assert ident not in in_lock,'nested file lock'
        if cleanup: attempted.set()
        with locked(self):
            in_lock.add(ident)
            if cleanup: entered.set()
            else: trace.append('file_lock')
            try: yield
            finally:
                in_lock.remove(ident)
                if not cleanup: trace.append('file_unlock')
    @contextmanager
    def tracked_lease(self,*args,**kwargs):
        nonlocal request_session
        assert args==(path,'user',f.uid,'restaurant_cover' if kind=='restaurant' else 'dish_image')
        assert set(kwargs)=={'session'}
        request_session=kwargs['session']
        with lease(self,*args,**kwargs): trace.append('lease'); yield
    def checked_user(self,uid):
        assert self.session is request_session and current_thread().ident in in_lock
        trace.append('user'); return user(self,uid)
    def checked_reference(self,field,value):
        assert self.session is request_session and current_thread().ident in in_lock
        trace.append(field); return reference(self,field,value)
    def cleanup():
        with Session(f.engine) as session: return service.cleanup(session,apply=True)
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='be06-cleanup') as pool:
        def inserted(self,*args):
            nonlocal future
            record=create(self,*args); trace.append('insert')
            future=pool.submit(cleanup)
            assert attempted.wait(5) and not entered.wait(.1)
            assert count(f,kind)==0  # Independent connection cannot see uncommitted insert.
            return record
        def serialized(record): trace.append('serialize'); return created(record)
        def committed(self):
            assert self is request_session and current_thread().ident in in_lock
            trace.append('commit'); return commit(self)
        def archived(self,destination,value):
            if value['status']=='attached': trace.append('archive')
            return write(self,destination,value)
        with monkeypatch.context() as patch:
            patch.setattr(LocalStorageService,'locked',tracked_lock)
            patch.setattr(LocalStorageService,'reference_lease',tracked_lease)
            patch.setattr(SubmissionRepository,'require_user',checked_user)
            patch.setattr(SubmissionRepository,'require_active_reference',checked_reference)
            patch.setattr(SubmissionRepository,'create',inserted)
            patch.setattr(SubmissionService,'created',staticmethod(serialized))
            patch.setattr(Session,'commit',committed)
            patch.setattr(LocalStorageService,'write_manifest',archived)
            submit(f,kind,payload=body(f,kind,**{image_field(kind):path}))
            assert future.result(timeout=10)==dict(candidates=0,deleted=0,repaired=0,errors=0)
    assert trace==['file_lock','lease','user']+(['restaurant_id','category_id'] if kind=='dish' else [])+[
        'insert','serialize','commit','archive','file_unlock']
    assert count(f,kind)==1 and image.exists() and service.read_manifest(path)[2]['status']=='attached'


@pytest.mark.parametrize('table',['app_user','restaurant','category'])
def test_identity_and_reference_locks_protect_validity_until_commit(submissions,monkeypatch,table):
    f=submissions; path=upload(f,'dish'); attempted,done=Event(),Event(); future=None
    model=f.m[table]; field={'app_user':'user_id','restaurant':'restaurant_id','category':'category_id'}[table]
    ident={'app_user':f.uid,'restaurant':f.rs[0],'category':f.cats[0]}[table]
    status='disabled' if table=='app_user' else 'offline'
    def change():
        with f.engine.begin() as conn:
            attempted.set()
            conn.execute(update(model).where(getattr(model,field)==ident).values(status=status))
        done.set()
    create=SubmissionRepository.create
    with ThreadPoolExecutor(max_workers=1) as pool:
        def before_commit(self,*args):
            nonlocal future
            row=create(self,*args)
            future=pool.submit(change)
            assert attempted.wait(5) and not done.wait(.1)
            return row
        with monkeypatch.context() as patch:
            patch.setattr(SubmissionRepository,'create',before_commit)
            submit(f,'dish',payload=body(f,'dish',image_path=path))
        future.result(timeout=10)
    assert done.is_set() and count(f,'dish')==1
    with Session(f.engine) as session: assert session.get(model,ident).status==status
    assert stored(f).read_manifest(path)[2]['status']=='attached'


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_concurrent_creation_same_image_after_archive_failure(submissions,monkeypatch,kind):
    f=submissions; path=upload(f,kind); payload=body(f,kind,**{image_field(kind):path})
    attempted=Event(); first_session=None; future=None
    lease,write=LocalStorageService.reference_lease,LocalStorageService.write_manifest
    @contextmanager
    def tracked(self,*args,**kwargs):
        nonlocal first_session
        if first_session is None: first_session=kwargs['session']
        elif kwargs['session'] is not first_session: attempted.set()
        with lease(self,*args,**kwargs): yield
    with ThreadPoolExecutor(max_workers=1) as pool:
        def failure(self,destination,manifest):
            nonlocal future
            if manifest['status']=='attached':
                future=pool.submit(lambda:submit(f,kind,payload=payload,status=409))
                assert attempted.wait(5) and not future.done()
                raise OSError('synthetic concurrent archive failure')
            return write(self,destination,manifest)
        with monkeypatch.context() as patch:
            patch.setattr(LocalStorageService,'reference_lease',tracked)
            patch.setattr(LocalStorageService,'write_manifest',failure)
            error(submit(f,kind,payload=payload,status=500),500,'INTERNAL_ERROR')
            error(future.result(timeout=15),409,'CONFLICT')
    assert count(f,kind)==1 and stored(f).read_manifest(path)[2]['status']=='temporary'
    with Session(f.engine) as session:
        assert stored(f).cleanup(session,apply=True)['repaired']==1
