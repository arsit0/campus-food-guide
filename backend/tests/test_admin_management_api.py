from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event, current_thread

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from app.core.admin_security import token_digest
from app.core.security import issue_token
from app.core.config import get_settings
from app.main import app
from app.repositories.admin_management_repository import AdminManagementRepository
from app.services.admin_management_service import AdminManagementService
from app.services.storage_service import LocalStorageService
from app.services.admin_auth_service import AdminAuthService
from app.schemas.admin_auth import AdminLoginRequest
from test_admin_auth_api import admin_db, bearer, error, login
from test_admin_auth_unit import PASSWORD
from test_upload_unit import changed, image_bytes

# Import the existing real-MySQL fixture and preserve its integration guard.
from test_admin_auth_api import pytestmark

RESTAURANT_FIELDS = {'restaurant_id','import_code','name','address','latitude','longitude',
    'location_source','location_accuracy_m','location_note','description','cover_image_path','status',
    'created_by','updated_by','created_at','updated_at'}
DISH_FIELDS = {'dish_id','import_code','restaurant_id','category_id','dish_name','description','price',
    'image_path','initial_score','status','created_by','updated_by','created_at','updated_at'}


@pytest.fixture
def management(admin_db,tmp_path):
    client,engine,m,uid,name,*_ = admin_db
    settings=changed(admin_db[6],upload_root=tmp_path/'images',upload_metadata_root=tmp_path/'metadata')
    app.dependency_overrides[get_settings]=lambda:settings
    token = login(admin_db)['data']['access_token']
    with engine.begin() as conn:
        def insert(table, **values):
            return conn.execute(text(f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join(':'+k for k in values)})"),values).lastrowid
        cats = [insert('category',category_name=name+'_cat'+str(i),status=status)
                for i,status in enumerate(['active','offline'])]
        rs = [insert('restaurant',name=name+'_restaurant'+str(i),address='test address',
                     latitude=22.799534,longitude=113.959910,location_source='synthetic',
                     location_accuracy_m=12.34,location_note='entry',description='original description',
                     cover_image_path='uploads/restaurants/synthetic.jpg',status=status,created_by=uid)
              for i,status in enumerate(['active','offline','active'])]
        ds = [insert('dish',restaurant_id=rs[ri],category_id=cats[ci],dish_name=name+'_dish'+str(i),
                     description='original description',price=12.50,initial_score=4.25,
                     image_path='uploads/dishes/synthetic.jpg',status=status,created_by=uid)
              for i,(ri,ci,status) in enumerate([(0,0,'active'),(0,1,'offline'),(1,0,'active'),(2,1,'offline')])]
    try:
        yield admin_db,token,rs,ds,cats
    finally:
        with engine.begin() as conn:
            for did in ds:
                conn.execute(text('DELETE FROM dish WHERE dish_id=:id'),dict(id=did))
            for rid in rs:
                conn.execute(text('DELETE FROM restaurant WHERE restaurant_id=:id'),dict(id=rid))
            for cid in cats:
                conn.execute(text('DELETE FROM category WHERE category_id=:id'),dict(id=cid))


def request(fixture,method,path,expected=200,**kwargs):
    admin,token,*_ = fixture
    response = admin[0].request(method,'/api/admin/'+path,headers=bearer(token),**kwargs)
    assert response.status_code == expected,response.text
    return response.json()


def upload_image(management,purpose,token=None):
    response=management[0][0].post('/api/uploads/images',headers=bearer(token or management[1]),
        data={'purpose':purpose},files={'file':('synthetic.png',image_bytes(),'image/png')})
    assert response.status_code==200,response.text
    return response.json()['data']['image_path']


def image_target(management,kind):
    if kind=='restaurants':
        return management[2][0],'cover_image_path','restaurant_cover','restaurant'
    return management[3][0],'image_path','dish_image','dish'


def storage():
    return LocalStorageService(app.dependency_overrides[get_settings]())


def test_six_endpoints_fields_and_full_lists(management):
    admin,token,rs,ds,cats = management
    uid=admin[3]
    for kind,ids,fields in [('restaurants',rs,RESTAURANT_FIELDS),('dishes',ds,DISH_FIELDS)]:
        body=request(management,'GET',kind)
        assert body['meta']==dict(page=1,page_size=20,total=len(ids),total_pages=1)
        key='restaurant_id' if kind=='restaurants' else 'dish_id'
        assert [item[key] for item in body['data']['items']] == ids
        assert all(set(item)==fields for item in body['data']['items'])
        for target in ids:
            data=request(management,'GET',f'{kind}/{target}')['data']
            assert set(data)==fields and data['created_by']==uid and data['updated_by'] is None
            assert data['created_at'].endswith('Z') and data['updated_at'].endswith('Z')
            assert 'openid' not in data and 'password_hash' not in data and 'token_hash' not in data
        data=request(management,'PATCH',f'{kind}/{ids[0]}',json={'description':'edited'})['data']
        assert data['description']=='edited' and data['updated_by']==uid
    assert isinstance(request(management,'GET',f'restaurants/{rs[0]}')['data']['latitude'],(int,float))
    assert isinstance(request(management,'GET',f'dishes/{ds[0]}')['data']['price'],(int,float))


def test_filters_and_pagination(management):
    _,_,rs,ds,cats=management
    for kind,total,active in [('restaurants',3,2),('dishes',4,2)]:
        for status,count in [('active',active),('offline',total-active)]:
            body=request(management,'GET',kind,params={'status':status,'page_size':1})
            assert body['meta']['total']==body['meta']['total_pages']==count
            assert all(item['status']==status for item in body['data']['items'])
        pages=[request(management,'GET',kind,params={'page':p,'page_size':1})['data']['items'][0]
               for p in range(1,total+1)]
        key='restaurant_id' if kind=='restaurants' else 'dish_id'
        assert [item[key] for item in pages]==(rs if kind=='restaurants' else ds)
        assert request(management,'GET',kind,params={'page':100})['data']['items']==[]
    for filters,expected in [({'restaurant_id':rs[0]},ds[:2]),({'category_id':cats[0]},[ds[0],ds[2]]),
        ({'status':'offline','restaurant_id':rs[0],'category_id':cats[1]},[ds[1]]),
        ({'restaurant_id':18446744073709551615},[])]:
        body=request(management,'GET','dishes',params=filters)
        assert [item['dish_id'] for item in body['data']['items']]==expected
        assert body['meta']['total']==len(expected)
        if not expected:
            assert body['meta']['total_pages']==0


def test_patch_all_restaurant_fields_and_clear_nullable(management):
    admin,token,rs,ds,cats=management
    before=request(management,'GET',f'restaurants/{rs[0]}')['data']
    payload=dict(name='New name',address='New address',latitude=23.1234567,longitude=114.1234567,
                 location_source='admin_map_poi_search',location_accuracy_m=None,location_note='Floor 2',
                 description='New description',cover_image_path=upload_image(management,'restaurant_cover'),status='offline')
    result=request(management,'PATCH',f'restaurants/{rs[0]}',json=payload)['data']
    assert all(result[key]==value for key,value in payload.items())
    assert result['updated_by']==admin[3] and result['created_by']==before['created_by']
    assert result['created_at']==before['created_at'] and result['import_code']==before['import_code']
    nullable=dict.fromkeys(['location_source','location_accuracy_m','location_note','description','cover_image_path'])
    cleared=request(management,'PATCH',f'restaurants/{rs[0]}',json=nullable)['data']
    assert all(cleared[key] is None for key in nullable)
    assert all(cleared[key]==result[key] for key in RESTAURANT_FIELDS-nullable.keys()-{'updated_at'})
    # A new request uses a new Session and sees the committed changes.
    assert request(management,'GET',f'restaurants/{rs[0]}')['data']==cleared


def test_patch_all_dish_fields_and_offline_references(management):
    admin,token,rs,ds,cats=management
    before=request(management,'GET',f'dishes/{ds[0]}')['data']
    # Admin management requires existing references, including existing offline rows.
    payload=dict(restaurant_id=rs[1],category_id=cats[1],dish_name='New dish',description='New description',
                 price=0,image_path=upload_image(management,'dish_image'),initial_score=5,status='offline')
    result=request(management,'PATCH',f'dishes/{ds[0]}',json=payload)['data']
    assert all(result[key]==value for key,value in payload.items())
    assert result['created_by']==before['created_by'] and result['created_at']==before['created_at']
    assert result['updated_by']==admin[3] and result['import_code']==before['import_code']
    nullable=dict.fromkeys(['description','price','image_path','initial_score'])
    result=request(management,'PATCH',f'dishes/{ds[0]}',json=nullable)['data']
    assert all(result[key] is None for key in nullable)
    assert result['restaurant_id']==rs[1] and result['dish_name']=='New dish'


def test_offline_reactivation_without_cascade(management):
    admin,token,rs,ds,cats=management
    client,engine,m,*_=admin
    assert client.get(f'/api/dishes/{ds[0]}').status_code==200
    request(management,'PATCH',f'restaurants/{rs[0]}',json={'status':'offline'})
    assert client.get(f'/api/restaurants/{rs[0]}').status_code==404
    assert client.get(f'/api/dishes/{ds[0]}').status_code==404
    with Session(engine) as session:
        assert session.get(m['dish'],ds[0]).status=='active'
        assert session.get(m['dish'],ds[1]).status=='offline'
    request(management,'PATCH',f'restaurants/{rs[0]}',json={'status':'active'})
    assert client.get(f'/api/dishes/{ds[0]}').status_code==200
    request(management,'PATCH',f'dishes/{ds[0]}',json={'status':'offline'})
    assert client.get(f'/api/dishes/{ds[0]}').status_code==404
    request(management,'PATCH',f'dishes/{ds[0]}',json={'status':'active'})
    assert client.get(f'/api/dishes/{ds[0]}').status_code==200


@pytest.mark.parametrize('kind,body',[
    ('restaurants',{}),('dishes',{}),('restaurants',{'name':None}),('restaurants',{'address':None}),
    ('restaurants',{'latitude':22}),('restaurants',{'longitude':113}),
    ('restaurants',{'latitude':91,'longitude':113}),('restaurants',{'latitude':22,'longitude':181}),
    ('restaurants',{'location_accuracy_m':-1}),('restaurants',{'status':'deleted'}),
    ('restaurants',{'updated_by':1}),('restaurants',{'import_code':'R0001'}),
    ('dishes',{'dish_name':None}),('dishes',{'restaurant_id':None}),('dishes',{'category_id':None}),
    ('dishes',{'price':-1}),('dishes',{'initial_score':.99}),('dishes',{'initial_score':5.01}),
    ('dishes',{'status':None}),('dishes',{'created_by':1}),('dishes',{'unknown':1}),
])
def test_invalid_patch_rejected_and_data_unchanged(management,kind,body):
    _,_,rs,ds,*_=management
    target=rs[0] if kind=='restaurants' else ds[0]
    before=request(management,'GET',f'{kind}/{target}')['data']
    response=request(management,'PATCH',f'{kind}/{target}',json=body,expected=400)
    assert response['error']['code']=='VALIDATION_ERROR' and response['request_id']
    assert request(management,'GET',f'{kind}/{target}')['data']==before


@pytest.mark.parametrize('field,value',[('restaurant_id',18446744073709551615),('category_id',4294967295)])
def test_missing_references_are_validation_errors(management,field,value):
    did=management[3][0]
    before=request(management,'GET',f'dishes/{did}')['data']
    body=request(management,'PATCH',f'dishes/{did}',json={field:value,'dish_name':'must roll back'},expected=400)
    assert body['error']['code']=='VALIDATION_ERROR' and body['error']['details']['field']==field
    assert request(management,'GET',f'dishes/{did}')['data']==before


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_missing_targets(management,kind):
    for method,kwargs in [('GET',{}),('PATCH',{'json':{'status':'offline'}})]:
        assert request(management,method,f'{kind}/18446744073709551615',expected=404,**kwargs)['error']['code']=='NOT_FOUND'


@pytest.mark.parametrize('path',['restaurants?status=deleted','dishes?status=deleted','restaurants?page=0',
    'dishes?page_size=101','restaurants?page_size=0','dishes?restaurant_id=abc','dishes?category_id=0'])
def test_query_validation(management,path):
    assert request(management,'GET',path,expected=400)['error']['code']=='VALIDATION_ERROR'


@pytest.mark.parametrize('mode',['missing','ordinary','invalid','expired','revoked','disabled','credential_disabled','role'])
def test_authentication_enforced_on_all_six_routes(management,mode):
    admin,token,rs,ds,cats=management
    client,engine,m,uid,name,ordinary,settings,*_=admin
    status,code=401,'AUTH_INVALID'
    headers=bearer(token)
    if mode=='missing':
        headers,code={},'AUTH_REQUIRED'
    elif mode=='ordinary':
        headers,status,code=bearer(issue_token(ordinary,settings)[0]),403,'FORBIDDEN'
    elif mode=='invalid':
        headers=bearer('adm_'+'a'*43)
    else:
        with Session(engine) as session:
            if mode in ('expired','revoked'):
                stored=session.get(m['admin_session'],token_digest(token))
                now=session.scalar(select(func.utc_timestamp()))
                if mode=='expired':
                    stored.created_at=now-timedelta(hours=9)
                    stored.expires_at=now-timedelta(hours=1)
                    code='AUTH_EXPIRED'
                else:
                    stored.revoked_at=now
            else:
                target=m['admin_credential'] if mode=='credential_disabled' else m['app_user']
                session.execute(update(target).where(target.user_id==uid).values(**(
                    {'role':'user'} if mode=='role' else {'status':'disabled'})))
                status,code=403,'FORBIDDEN' if mode=='role' else 'ACCOUNT_DISABLED'
            session.commit()
    paths=[('GET','restaurants',None),('GET',f'restaurants/{rs[0]}',None),
           ('PATCH',f'restaurants/{rs[0]}',{'name':'unauthorized'}),('GET','dishes',None),
           ('GET',f'dishes/{ds[0]}',None),('PATCH',f'dishes/{ds[0]}',{'dish_name':'unauthorized'})]
    for index,(method,path,payload) in enumerate(paths):
        response=client.request(method,'/api/admin/'+path,headers=headers,json=payload)
        # Detection of disabled identities revokes the token; subsequent calls see revocation.
        expected_status,expected_code=(401,'AUTH_INVALID') if mode in ('disabled','credential_disabled','role') and index else (status,code)
        error(response,expected_status,expected_code)
    with Session(engine) as session:
        assert session.get(m['restaurant'],rs[0]).name!='unauthorized'
        assert session.get(m['dish'],ds[0]).dish_name!='unauthorized'


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_patch_and_last_used_share_commit_and_rollback(management,monkeypatch,kind):
    admin,token,rs,ds,cats=management
    client,engine,m,*_=admin
    model=m['restaurant'] if kind=='restaurants' else m['dish']
    target=rs[0] if kind=='restaurants' else ds[0]
    field='name' if kind=='restaurants' else 'dish_name'
    with Session(engine) as session:
        before=getattr(session.get(model,target),field)
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is None
    original=AdminManagementRepository.apply_changes
    observed=[]
    def fail_after_flush(self,record,changes,admin_id):
        original(self,record,changes,admin_id)
        with Session(engine) as observer:
            observed.append((getattr(observer.get(model,target),field),
                             observer.get(m['admin_session'],token_digest(token)).last_used_at))
        raise RuntimeError('synthetic business failure')
    with monkeypatch.context() as patch:
        patch.setattr(AdminManagementRepository,'apply_changes',fail_after_flush)
        response=client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:'uncommitted'})
    error(response,500,'INTERNAL_ERROR')
    assert observed==[(before,None)]
    with Session(engine) as session:
        assert getattr(session.get(model,target),field)==before
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is None
    def fail_commit(self):
        raise RuntimeError('synthetic commit failure')
    with monkeypatch.context() as patch:
        patch.setattr(Session,'commit',fail_commit)
        response=client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:'must not succeed'})
    error(response,500,'INTERNAL_ERROR')
    with Session(engine) as session:
        assert getattr(session.get(model,target),field)==before
    request(management,'PATCH',f'{kind}/{target}',json={field:'committed'})
    with Session(engine) as session:
        assert getattr(session.get(model,target),field)=='committed'
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is not None


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_image_attachment_omission_same_and_clear(management,monkeypatch,kind):
    admin,token,*_=management
    target,field,purpose,table=image_target(management,kind)
    old=request(management,'GET',f'{kind}/{target}')['data'][field]
    def forbidden(*args,**kwargs):
        raise AssertionError('unchanged/null/omitted images must not construct storage')
    with monkeypatch.context() as patch:
        patch.setattr('app.api.admin_management.LocalStorageService',forbidden)
        assert request(management,'PATCH',f'{kind}/{target}',json={field:old})['data'][field]==old
        assert request(management,'PATCH',f'{kind}/{target}',json={'description':'omitted'})['data'][field]==old
    path=upload_image(management,purpose)
    result=request(management,'PATCH',f'{kind}/{target}',json={field:path})['data']
    assert result[field]==path and result['updated_by']==admin[3]
    service=storage()
    assert service.read_manifest(path)[2]['status']=='attached'
    with Session(admin[1]) as session:
        assert getattr(session.get(admin[2][table],target),field)==path
    with monkeypatch.context() as patch:
        patch.setattr('app.api.admin_management.LocalStorageService',forbidden)
        assert request(management,'PATCH',f'{kind}/{target}',json={field:path})['data'][field]==path
        assert request(management,'PATCH',f'{kind}/{target}',json={field:None})['data'][field] is None
    assert service.paths(path)[0].exists() and service.read_manifest(path)[2]['status']=='attached'


@pytest.mark.parametrize('kind',['restaurants','dishes'])
@pytest.mark.parametrize('race',['third_path','already_target'])
def test_concurrent_path_recheck_uses_locked_current_record(management,monkeypatch,kind,race):
    admin,token,*_=management
    target,field,purpose,table=image_target(management,kind)
    path=upload_image(management,purpose)
    with Session(admin[1]) as session:
        initial=getattr(session.get(admin[2][table],target),field)
    requested=initial if race=='third_path' else path
    concurrent='uploads/legacy/concurrent.jpg' if race=='third_path' else path
    original=AdminManagementRepository._get
    changed_once=False
    def get(self,model,key,value,lock):
        nonlocal changed_once
        record=original(self,model,key,value,lock)
        if model.__table__.name==table and not lock and not changed_once:
            changed_once=True
            with admin[1].begin() as conn:
                conn.execute(update(model).where(key==value).values(**{field:concurrent}))
        return record
    with monkeypatch.context() as patch:
        patch.setattr(AdminManagementRepository,'_get',get)
        result=request(management,'PATCH',f'{kind}/{target}',json={field:requested},
                       expected=409 if race=='third_path' else 200)
    if race=='third_path':
        assert result['error']['code']=='CONFLICT'
        assert storage().read_manifest(path)[2]['status']=='temporary'
    else:
        assert result['data'][field]==path and storage().read_manifest(path)[2]['status']=='attached'
    with Session(admin[1]) as session:
        assert getattr(session.get(admin[2][table],target),field)==concurrent


@pytest.mark.parametrize('kind',['restaurants','dishes'])
@pytest.mark.parametrize('case',['wrong_purpose','other_admin','user','fake','missing_manifest',
    'invalid_manifest','missing_file','size','sha256','attached','limit'])
def test_invalid_image_reference_keeps_record_and_manifest(management,monkeypatch,kind,case):
    admin,token,*_=management
    client,engine,m,uid,name,ordinary,*_=admin
    target,field,purpose,_=image_target(management,kind)
    before=request(management,'GET',f'{kind}/{target}')['data']
    source_token=token
    if case=='other_admin':
        with Session(engine) as session:
            AdminAuthService(session).initialize_admin(AdminLoginRequest(username=name+'_b',password=PASSWORD))
        source_token=login(admin,username=name+'_b')['data']['access_token']
    elif case=='user':
        source_token=issue_token(ordinary,app.dependency_overrides[get_settings]())[0]
    path=upload_image(management,('dish_image' if purpose=='restaurant_cover' else 'restaurant_cover')
                      if case=='wrong_purpose' else purpose,source_token)
    service=storage()
    image,meta=service.paths(path)
    if case=='fake': path='uploads/../../forged.png'
    if case=='missing_manifest': meta.unlink()
    if case=='invalid_manifest': meta.write_text('[]',encoding='utf-8')
    if case=='missing_file': image.unlink()
    if case=='size': image.write_bytes(image.read_bytes()+b'x')
    if case=='sha256':
        data=image.read_bytes(); image.write_bytes(bytes([data[0]^1])+data[1:])
    if case=='attached': service.mark_upload_attached(path)
    if case=='limit':
        settings=changed(service.settings,upload_max_bytes=image.stat().st_size-1)
        app.dependency_overrides[get_settings]=lambda:settings
    manifest_before=meta.read_bytes() if meta.exists() else None
    file_before=image.read_bytes() if image.exists() else None
    status=403 if case in ('wrong_purpose','other_admin','user') else 400
    response=client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),
                          json={field:path,'description':'must not persist'})
    error(response,status,'FORBIDDEN' if status==403 else 'VALIDATION_ERROR')
    assert request(management,'GET',f'{kind}/{target}')['data']==before
    assert (meta.read_bytes() if meta.exists() else None)==manifest_before
    assert (image.read_bytes() if image.exists() else None)==file_before


@pytest.mark.parametrize('kind',['restaurants','dishes'])
@pytest.mark.parametrize('stage',['flush','serialize','commit'])
def test_image_failure_rolls_back_business_and_auth(management,monkeypatch,kind,stage):
    admin,token,*_=management
    client,engine,m,*_=admin
    target,field,purpose,table=image_target(management,kind)
    path=upload_image(management,purpose)
    with Session(engine) as session:
        before=getattr(session.get(m[table],target),field)
        session.get(m['admin_session'],token_digest(token)).last_used_at=None
        session.commit()
    original=AdminManagementRepository.apply_changes
    def fail(*args,**kwargs): raise RuntimeError('synthetic image transaction failure')
    def flushed(self,*args):
        original(self,*args)
        with Session(engine) as observer:
            assert getattr(observer.get(m[table],target),field)==before
            assert observer.get(m['admin_session'],token_digest(token)).last_used_at is None
        fail()
    with monkeypatch.context() as patch:
        if stage=='flush': patch.setattr(AdminManagementRepository,'apply_changes',flushed)
        elif stage=='serialize': patch.setattr(AdminManagementService,'serialize',staticmethod(fail))
        else: patch.setattr(Session,'commit',fail)
        error(client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:path}),500,'INTERNAL_ERROR')
    with Session(engine) as session:
        assert getattr(session.get(m[table],target),field)==before
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is None
    assert storage().read_manifest(path)[2]['status']=='temporary'


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_archive_failure_after_commit_repaired_by_cleanup(management,monkeypatch,kind):
    admin,token,*_=management
    client,engine,m,*_=admin
    target,field,purpose,table=image_target(management,kind)
    path=upload_image(management,purpose)
    original=LocalStorageService.write_manifest
    def fail(self,destination,manifest):
        if manifest['status']=='attached': raise OSError('synthetic archive failure')
        original(self,destination,manifest)
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'write_manifest',fail)
        error(client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:path}),500,'INTERNAL_ERROR')
    service=storage()
    assert service.read_manifest(path)[2]['status']=='temporary'
    with Session(engine) as session:
        assert getattr(session.get(m[table],target),field)==path
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is not None
        assert service.cleanup(session,apply=True)==dict(candidates=0,deleted=0,repaired=1,errors=0)
    assert service.read_manifest(path)[2]['status']=='attached'


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_image_lease_lock_commit_order_and_concurrent_cleanup(management,monkeypatch,kind):
    admin,token,*_=management
    client,engine,m,*_=admin
    target,field,purpose,table=image_target(management,kind)
    path=upload_image(management,purpose)
    service=storage()
    image,meta,manifest=service.read_manifest(path)
    manifest['uploaded_at']='2020-01-01T00:00:00Z'  # Cleanup would delete it without the lease.
    service.write_manifest(meta,manifest)
    with Session(engine) as session:
        before=getattr(session.get(m[table],target),field)
        session.get(m['admin_session'],token_digest(token)).last_used_at=None
        session.commit()
    attempted,entered=Event(),Event()
    trace=[]; active=False; future=None; request_session=None
    locked,lease,get,apply,commit=(LocalStorageService.locked,LocalStorageService.reference_lease,
        AdminManagementRepository._get,AdminManagementRepository.apply_changes,Session.commit)
    @contextmanager
    def tracked_lock(self):
        cleanup=current_thread().name.startswith('image-cleanup')
        if cleanup: attempted.set()
        with locked(self):
            if cleanup: entered.set()
            yield
    @contextmanager
    def tracked_lease(self,*args,**kwargs):
        nonlocal active
        with lease(self,*args,**kwargs):
            active=True; trace.append('lease')
            try: yield
            finally: active=False
        trace.append('attached')
    def tracked_get(self,model,key,value,lock):
        if model.__table__.name==table:
            trace.append('row_lock' if lock else 'read')
            if lock: assert active
        return get(self,model,key,value,lock)
    def cleanup():
        with Session(engine) as session: return service.cleanup(session,apply=True)
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='image-cleanup') as pool:
        def tracked_apply(self,*args):
            nonlocal future,request_session
            request_session=self.session
            apply(self,*args)
            future=pool.submit(cleanup)
            assert attempted.wait(5) and not entered.wait(.1)
            with Session(engine) as observer:
                assert getattr(observer.get(m[table],target),field)==before
                assert observer.get(m['admin_session'],token_digest(token)).last_used_at is None
        def tracked_commit(self):
            assert self is request_session
            trace.append('commit_inside' if active else 'auth_commit')
            return commit(self)
        with monkeypatch.context() as patch:
            patch.setattr(LocalStorageService,'locked',tracked_lock)
            patch.setattr(LocalStorageService,'reference_lease',tracked_lease)
            patch.setattr(AdminManagementRepository,'_get',tracked_get)
            patch.setattr(AdminManagementRepository,'apply_changes',tracked_apply)
            patch.setattr(Session,'commit',tracked_commit)
            response=client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:path})
            assert response.status_code==200,response.text
            assert future.result(timeout=10)==dict(candidates=0,deleted=0,repaired=0,errors=0)
    assert trace==['read','lease','row_lock','commit_inside','attached','auth_commit']
    assert image.exists() and service.read_manifest(path)[2]['status']=='attached'


def second_image_target(management,kind):
    return management[2][1] if kind=='restaurants' else management[3][1]


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_committed_unarchived_image_cannot_bind_second_record(management,monkeypatch,kind):
    admin,token,*_=management
    client,engine,m,*_=admin
    first,field,purpose,table=image_target(management,kind)
    second=second_image_target(management,kind)
    path=upload_image(management,purpose)
    with Session(engine) as session:
        original_second=getattr(session.get(m[table],second),field)
    original=LocalStorageService.write_manifest
    def fail(self,destination,manifest):
        if manifest['status']=='attached': raise OSError('synthetic attachment failure')
        return original(self,destination,manifest)
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'write_manifest',fail)
        error(client.patch(f'/api/admin/{kind}/{first}',headers=bearer(token),json={field:path}),500,'INTERNAL_ERROR')
    service=storage()
    meta=service.paths(path)[1]
    before=meta.read_bytes()
    with Session(engine) as session:
        assert getattr(session.get(m[table],first),field)==path
        session.get(m['admin_session'],token_digest(token)).last_used_at=None
        session.commit()
    error(client.patch(f'/api/admin/{kind}/{second}',headers=bearer(token),
                       json={field:path,'description':'must roll back'}),409,'CONFLICT')
    assert meta.read_bytes()==before and service.read_manifest(path)[2]['status']=='temporary'
    with Session(engine) as session:
        assert getattr(session.get(m[table],second),field)==original_second
        assert session.get(m[table],second).description=='original description'
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is None
    # Same-record retry remains ordinary idempotence, even before cleanup repairs metadata.
    assert request(management,'PATCH',f'{kind}/{first}',json={field:path})['data'][field]==path
    assert meta.read_bytes()==before
    with Session(engine) as session:
        assert service.cleanup(session,apply=True)==dict(candidates=0,deleted=0,repaired=1,errors=0)
    assert service.read_manifest(path)[2]['status']=='attached'
    assert request(management,'PATCH',f'{kind}/{first}',json={field:path})['data'][field]==path


@pytest.mark.parametrize('kind',['restaurants','dishes'])
@pytest.mark.parametrize('reference_table',['restaurant','dish','restaurant_submission','dish_submission','community_note_image'])
def test_temporary_image_checks_all_five_business_reference_fields(management,kind,reference_table):
    admin,token,rs,ds,cats=management
    client,engine,m,_,_,ordinary,*_=admin
    target,field,purpose,table=image_target(management,kind)
    path=upload_image(management,purpose)
    extra=[]
    try:
        with engine.begin() as conn:
            def insert(table_name,pk,**values):
                ident=conn.execute(text(f"INSERT INTO {table_name} ({','.join(values)}) VALUES ({','.join(':'+k for k in values)})"),values).lastrowid
                extra.append((table_name,pk,ident)); return ident
            if reference_table in ('restaurant','dish'):
                model=m[reference_table]
                image_field='cover_image_path' if reference_table=='restaurant' else 'image_path'
                key=model.restaurant_id if reference_table=='restaurant' else model.dish_id
                conn.execute(update(model).where(key==(rs[1] if reference_table=='restaurant' else ds[1])).values(**{image_field:path}))
            elif reference_table=='restaurant_submission':
                insert(reference_table,'submission_id',user_id=ordinary,name='synthetic',address='test',cover_image_path=path)
            elif reference_table=='dish_submission':
                insert(reference_table,'submission_id',user_id=ordinary,restaurant_id=rs[0],category_id=cats[0],dish_name='synthetic',image_path=path)
            else:
                note=insert('community_note','note_id',user_id=ordinary,title='synthetic',content='test')
                insert(reference_table,'image_id',note_id=note,image_path=path,sort_order=1)
        before=request(management,'GET',f'{kind}/{target}')['data']
        meta=storage().paths(path)[1]; manifest_before=meta.read_bytes()
        error(client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:path}),409,'CONFLICT')
        assert request(management,'GET',f'{kind}/{target}')['data']==before
        assert meta.read_bytes()==manifest_before
    finally:
        with engine.begin() as conn:
            for name,pk,ident in reversed(extra):
                conn.execute(text(f'DELETE FROM {name} WHERE {pk}=:id'),{'id':ident})


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_reuse_scan_current_read_sees_commit_after_snapshot(management,monkeypatch,kind):
    admin,token,*_=management
    client,engine,m,*_=admin
    target,field,purpose,table=image_target(management,kind)
    first=second_image_target(management,kind)
    path=upload_image(management,purpose)
    original=AdminManagementRepository._get
    injected=False
    def get(self,model,key,value,lock):
        nonlocal injected
        record=original(self,model,key,value,lock)
        if model.__table__.name==table and not lock and not injected:
            injected=True
            with engine.begin() as conn:
                conn.execute(update(model).where(key==first).values(**{field:path}))
            # The caller already established a repeatable-read snapshot before the commit.
            assert self.session.scalar(text(f'SELECT COUNT(*) FROM {table} WHERE {field}=:path'),{'path':path})==0
        return record
    with monkeypatch.context() as patch:
        patch.setattr(AdminManagementRepository,'_get',get)
        error(client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:path}),409,'CONFLICT')
    assert injected and storage().read_manifest(path)[2]['status']=='temporary'
    with Session(engine) as session:
        assert getattr(session.get(m[table],target),field)!=path
        assert getattr(session.get(m[table],first),field)==path


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_reuse_query_failure_rejects_before_target_row_lock(management,monkeypatch,kind):
    admin,token,*_=management
    client,engine,m,*_=admin
    target,field,purpose,table=image_target(management,kind)
    path=upload_image(management,purpose)
    with Session(engine) as session:
        before=getattr(session.get(m[table],target),field)
        session.get(m['admin_session'],token_digest(token)).last_used_at=None
        session.commit()
    scalar,get=Session.scalar,AdminManagementRepository._get
    failed=False
    def fail_query(self,statement,*args,**kwargs):
        nonlocal failed
        if str(statement).startswith('SELECT 1 FROM restaurant WHERE cover_image_path=:path'):
            failed=True
            raise OperationalError('synthetic reference lookup failure',{},RuntimeError('synthetic'))
        return scalar(self,statement,*args,**kwargs)
    def no_target_lock(self,model,key,value,lock):
        if model.__table__.name==table: assert not lock
        return get(self,model,key,value,lock)
    with monkeypatch.context() as patch:
        patch.setattr(Session,'scalar',fail_query)
        patch.setattr(AdminManagementRepository,'_get',no_target_lock)
        error(client.patch(f'/api/admin/{kind}/{target}',headers=bearer(token),json={field:path}),500,'INTERNAL_ERROR')
    assert failed and storage().read_manifest(path)[2]['status']=='temporary'
    with Session(engine) as session:
        assert getattr(session.get(m[table],target),field)==before
        assert session.get(m['admin_session'],token_digest(token)).last_used_at is None


@pytest.mark.parametrize('kind',['restaurants','dishes'])
def test_concurrent_binding_after_archive_failure_has_only_one_winner(management,monkeypatch,kind):
    admin,token,*_=management
    client,engine,m,*_=admin
    first,field,purpose,table=image_target(management,kind)
    second=second_image_target(management,kind)
    path=upload_image(management,purpose)
    attempted=Event(); future=None
    lease,write=LocalStorageService.reference_lease,LocalStorageService.write_manifest
    @contextmanager
    def tracked(self,*args,**kwargs):
        if kwargs.get('current_reference')==(table,second): attempted.set()
        with lease(self,*args,**kwargs): yield
    with ThreadPoolExecutor(max_workers=1) as pool:
        def archive_failure(self,destination,manifest):
            nonlocal future
            if manifest['status']=='attached':
                future=pool.submit(lambda:client.patch(f'/api/admin/{kind}/{second}',headers=bearer(token),json={field:path}))
                assert attempted.wait(5) and not future.done()
                raise OSError('synthetic archive failure with concurrent binder')
            return write(self,destination,manifest)
        with monkeypatch.context() as patch:
            patch.setattr(LocalStorageService,'reference_lease',tracked)
            patch.setattr(LocalStorageService,'write_manifest',archive_failure)
            error(client.patch(f'/api/admin/{kind}/{first}',headers=bearer(token),json={field:path}),500,'INTERNAL_ERROR')
            error(future.result(timeout=15),409,'CONFLICT')
    assert storage().read_manifest(path)[2]['status']=='temporary'
    with Session(engine) as session:
        assert getattr(session.get(m[table],first),field)==path
        assert getattr(session.get(m[table],second),field)!=path
        assert session.scalar(text(f'SELECT COUNT(*) FROM {table} WHERE {field}=:path'),{'path':path})==1
