from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Event
import json

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.core.admin_security import token_digest
from app.repositories.admin_review_repository import AdminReviewRepository
from app.repositories.note_repository import NoteRepository
from app.services.admin_review_service import AdminReviewService
from app.services.admin_auth_service import AdminAuthService
from app.services.note_service import NoteService
from app.services.storage_service import LocalStorageService
from app.schemas.admin_auth import AdminLoginRequest
from test_admin_auth_api import admin_db, bearer, error, pytestmark
from test_admin_auth_unit import PASSWORD
from test_admin_management_api import management, RESTAURANT_FIELDS as AR, DISH_FIELDS as AD
from test_submissions_api import submissions, submit, body, upload, image_field, mine, stored, RESTAURANT_FIELDS as RS, DISH_FIELDS as DS
from test_notes_api import notes, create, state, mutate, counts, get, upload as note_upload

AN=set('note_id user_id title content status reviewer_id review_comment reviewed_at created_at updated_at deleted_at author images'.split())


@pytest.fixture
def review(notes):
    f=notes; f.name='review_'+f.name
    try: yield f
    finally:
        with f.engine.begin() as conn:
            for table in ('dish_submission','restaurant_submission'):
                m=f.m[table]; conn.execute(m.__table__.delete().where(m.user_id.in_([f.uid,f.other_id])))
            for kind,field in [('dish','dish_name'),('restaurant','name')]:
                m=f.m[kind]; ids=select(getattr(m,kind+'_id')).where(getattr(m,field).startswith(f.name))
                if kind=='dish':
                    for child in ('dish_rating','dish_favorite'):
                        c=f.m[child]; conn.execute(c.__table__.delete().where(c.dish_id.in_(ids)))
                conn.execute(m.__table__.delete().where(getattr(m,field).startswith(f.name)))


def plural(kind): return 'restaurants' if kind=='restaurant' else 'dishes'
def endpoint(kind,sid,action=None): return f'submissions/{plural(kind)}/{sid}'+('/'+action if action else '')
def payload(kind): return dict(latitude=22.799534,longitude=113.959910,location_note=' entry ') if kind=='restaurant' else {}


def request(f,method,path,*,token=None,status=200,**kwargs):
    r=f.client.request(method,'/api/admin/'+path,headers=bearer(token or f.admin_token),**kwargs)
    assert r.status_code==status,r.text
    return r.json()


def new_submission(f,kind,with_image=False):
    path=upload(f,kind) if with_image else None
    sid=submit(f,kind,payload=body(f,kind,description='original',**{image_field(kind):path})).json()['data']['submission_id']
    return sid,path


def decide(f,kind,sid,action='approve',**kwargs):
    return request(f,'POST',endpoint(kind,sid,action),json=payload(kind) if action=='approve' else {'review_note':' reason '},**kwargs)


def formal_count(f,kind):
    with Session(f.engine) as s: return s.scalar(select(func.count()).select_from(f.m[kind]))


@contextmanager
def second_admin(f):
    name='r8_'+f.name[-12:]
    with Session(f.engine) as s:
        svc=AdminAuthService(s); uid=svc.initialize_admin(AdminLoginRequest(username=name,password=PASSWORD))
        token=svc.login(AdminLoginRequest(username=name,password=PASSWORD))['access_token']
    try: yield uid,token
    finally:
        with f.engine.begin() as c:
            c.execute(f.m['admin_session'].__table__.delete().where(f.m['admin_session'].admin_user_id==uid))
            c.execute(f.m['admin_credential'].__table__.delete().where(f.m['admin_credential'].user_id==uid))
            c.execute(f.m['app_user'].__table__.delete().where(f.m['app_user'].user_id==uid))


@pytest.mark.parametrize('mode',['missing','ordinary','invalid','expired','revoked','credential','user','role'])
def test_twelve_routes_authentication_matrix(review,mode):
    f=review; token=f.admin_token; expected=401
    if mode=='ordinary': token=f.token; expected=403
    if mode=='invalid': token='adm_'+'z'*43
    if mode in ('credential','user','role'): expected=403
    with f.engine.begin() as c:
        if mode in ('expired','revoked'):
            changes=dict(created_at=datetime(2019,1,1),expires_at=datetime(2020,1,1)) if mode=='expired' else dict(revoked_at=datetime(2026,1,1))
            c.execute(update(f.m['admin_session']).where(f.m['admin_session'].token_hash==token_digest(token)).values(**changes))
        if mode in ('credential','user','role'):
            model=f.m['admin_credential' if mode=='credential' else 'app_user']
            c.execute(update(model).where(model.user_id==f.admin_id).values(**({'role':'user'} if mode=='role' else {'status':'disabled'})))
    routes=[('GET','submissions',None),('GET','notes',None),('GET','notes/1',None)]
    for kind in ('restaurant','dish'):
        routes += [('GET',endpoint(kind,1),None),('POST',endpoint(kind,1,'approve'),payload(kind)),('POST',endpoint(kind,1,'reject'),{'review_note':'r'})]
    routes += [('POST','notes/1/'+action,{'review_comment':'r'} if action=='reject' else {}) for action in ('approve','reject','offline')]
    assert len(routes)==12
    for index,(method,path,data) in enumerate(routes):
        r=f.client.request(method,'/api/admin/'+path,headers={} if mode=='missing' else bearer(token),
            params={'type':'restaurant'} if path=='submissions' else None,**({'json':data} if data is not None else {}))
        actual_expected=401 if index and mode in ('credential','user','role') else expected
        assert r.status_code==actual_expected,r.text  # First rejection durably revokes the session.
        assert r.json()['request_id'] and 'password_hash' not in r.text and token not in r.text


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('image_state',['none','attached','temporary'])
def test_approval_end_to_end_full_fields_and_inherited_image(review,kind,image_state):
    f=review; sid,path=new_submission(f,kind,image_state!='none'); before=formal_count(f,kind)
    service=stored(f)
    if path and image_state=='temporary':
        _,meta,v=service.read_manifest(path); v['status']='temporary'; v['uploaded_at']='2020-01-01T00:00:00Z'; service.write_manifest(meta,v)
    original=service.paths(path)[1].read_bytes() if path else None
    data=decide(f,kind,sid)['data']; sub=data['submission']; formal=data[kind]
    assert set(data)=={'submission',kind} and set(sub)==(RS if kind=='restaurant' else DS)
    assert set(formal)==(AR if kind=='restaurant' else AD)
    assert sub['status']=='approved' and sub['reviewer_id']==f.admin_id and sub['review_note'] is None
    assert sub['reviewed_at'].endswith('Z') and sub['approved_'+kind+'_id']==formal[kind+'_id']
    assert formal['import_code'] is None and formal['status']=='active'
    assert formal['created_by']==formal['updated_by']==f.admin_id and formal_count(f,kind)==before+1
    assert formal['description']==sub['description']=='original' and formal[image_field(kind)]==sub[image_field(kind)]==path
    if kind=='restaurant':
        for key,value in payload(kind).items(): assert formal[key]==sub[key]==value
        assert formal['location_source']==sub['location_source']=='admin_map_poi_search'
        assert formal['location_accuracy_m'] is sub['location_accuracy_m'] is None
    else:
        assert formal['initial_score'] is None and formal['restaurant_id']==f.rs[0] and formal['category_id']==f.cats[0]
    assert mine(f)['data']['items'][0]['submission']==sub
    public=f.client.get('/api/'+plural(kind)+'/'+str(formal[kind+'_id']))
    assert public.status_code==200,public.text
    if kind=='dish':
        assert public.json()['data']['rating_score'] is None and public.json()['data']['user_rating_count']==0
    if path:
        assert service.paths(path)[1].read_bytes()==original  # No ownership rewrite/archive during approval.
        assert request(f,'PATCH',plural(kind)+'/'+str(formal[kind+'_id']),json={image_field(kind):path})['data'][image_field(kind)]==path
        with Session(f.engine) as s:
            result=service.cleanup(s,apply=True)
        assert result['errors']==0 and service.read_manifest(path)[2]['status']=='attached'
    for action in ('approve','reject'):
        assert decide(f,kind,sid,action,status=409)['error']['code']=='INVALID_STATE'
    assert formal_count(f,kind)==before+1


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_real_archive_failure_submission_can_be_approved_then_repaired(review,monkeypatch,kind):
    f=review; path=upload(f,kind); original=LocalStorageService.write_manifest
    def fail(self,destination,value):
        if value['status']=='attached': raise OSError('synthetic archive failure')
        return original(self,destination,value)
    with monkeypatch.context() as p:
        p.setattr(LocalStorageService,'write_manifest',fail)
        submit(f,kind,payload=body(f,kind,**{image_field(kind):path}),status=500)
    sid=mine(f)['data']['items'][0]['submission_id']
    assert stored(f).read_manifest(path)[2]['status']=='temporary'
    decide(f,kind,sid)
    with Session(f.engine) as s: assert stored(f).cleanup(s,apply=True)['repaired']==1
    assert stored(f).read_manifest(path)[2]['status']=='attached'


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_rejection_preserves_original_image_and_creates_no_formal_record(review,kind):
    f=review; sid,path=new_submission(f,kind,True); n=formal_count(f,kind); service=stored(f)
    before=[p.read_bytes() for p in service.paths(path)]
    result=decide(f,kind,sid,'reject')['data']
    assert set(result)==(RS if kind=='restaurant' else DS)
    assert result['status']=='rejected' and result['review_note']==' reason ' and result['reviewer_id']==f.admin_id
    assert result['approved_'+kind+'_id'] is None and formal_count(f,kind)==n
    assert before==[p.read_bytes() for p in service.paths(path)]
    assert request(f,'GET',endpoint(kind,sid))['data']==result
    for action in ('approve','reject'): decide(f,kind,sid,action,status=409)


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_submission_list_fields_status_author_order_and_pagination(review,kind):
    f=review; ids=[new_submission(f,kind)[0] for _ in range(4)]
    decide(f,kind,ids[0]); decide(f,kind,ids[1],'reject')
    other=submit(f,kind,token=f.other_token).json()['data']['submission_id']
    model=f.m[kind+'_submission']
    with f.engine.begin() as c: c.execute(update(model).values(created_at=datetime(2026,12,1)))
    expected=sorted(ids[2:]+[other],reverse=True)
    result=request(f,'GET','submissions',params={'type':kind,'page_size':2})
    assert result['meta']==dict(page=1,page_size=2,total=3,total_pages=2)
    assert [r['submission_id'] for r in result['data']['items']]==expected[:2]
    for r in result['data']['items']:
        assert set(r)==(RS if kind=='restaurant' else DS)|{'author'}
        assert set(r['author'])=={'user_id','nickname','avatar_url'} and r['author']['user_id']==r['user_id']
    assert request(f,'GET','submissions',params={'type':kind,'page':2,'page_size':2})['data']['items'][0]['submission_id']==expected[2]
    for status,sid in [('approved',ids[0]),('rejected',ids[1])]:
        r=request(f,'GET','submissions',params={'type':kind,'status':status})
        assert r['meta']['total']==1 and r['data']['items'][0]['submission_id']==sid
    r=request(f,'GET','submissions',params={'type':kind,'page':10**30})
    assert r['meta']['total']==3 and r['data']['items']==[]
    assert 'openid' not in json.dumps(result) and 'token' not in json.dumps(result)


@pytest.mark.parametrize('path,params',[
    ('submissions',{}),('submissions',{'type':'note'}),('submissions',{'type':'restaurant','status':'offline'}),
    ('submissions',{'type':'dish','page':0}),('submissions',{'type':'dish','page_size':101}),
    ('notes',{'status':'active'}),('notes',{'page_size':0}),('notes/0',{}),('notes/18446744073709551616',{}),
    ('submissions/restaurants/0',{}),('submissions/dishes/18446744073709551616',{})])
def test_invalid_review_queries_and_ids(review,path,params):
    request(review,'GET',path,params=params,status=400)


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('corrupt',['owner','owner_type','purpose','path','manifest_missing','manifest_json','file_missing','size','hash','max'])
def test_inherited_image_validation_fails_closed_without_changes(review,kind,corrupt):
    f=review; sid,path=new_submission(f,kind,True); service=stored(f); target,meta,value=service.read_manifest(path)
    if corrupt=='owner': value['owner_id']=f.other_id
    if corrupt=='owner_type': value['owner_type']='admin'
    if corrupt=='purpose': value['purpose']='note_image'
    if corrupt=='hash': value['sha256']='0'*64
    if corrupt=='max': value['size_bytes']=f.settings.upload_max_bytes+1
    service.write_manifest(meta,value)
    if corrupt=='manifest_missing': meta.unlink()
    if corrupt=='manifest_json': meta.write_text('broken')
    if corrupt=='file_missing': target.unlink()
    if corrupt=='size': target.write_bytes(b'bad')
    if corrupt=='path':
        with f.engine.begin() as c:
            m=f.m[kind+'_submission']; c.execute(update(m).where(m.submission_id==sid).values(**{image_field(kind):'../outside.png'}))
    before=formal_count(f,kind); files={p:p.read_bytes() for p in (target,meta) if p.exists()}
    r=decide(f,kind,sid,status=400)
    assert r['error']['details']['field']==image_field(kind)
    assert request(f,'GET',endpoint(kind,sid))['data']['status']=='pending' and formal_count(f,kind)==before
    assert all(p.read_bytes()==data for p,data in files.items())


@pytest.mark.parametrize('field',['restaurant_id','category_id'])
def test_dish_approval_rechecks_active_references(review,field):
    f=review; sid,_=new_submission(f,'dish'); model=f.m['restaurant' if field=='restaurant_id' else 'category']
    rid=f.rs[0] if field=='restaurant_id' else f.cats[0]
    with f.engine.begin() as c: c.execute(update(model).where(getattr(model,field)==rid).values(status='offline'))
    r=decide(f,'dish',sid,status=400)
    assert r['error']['details']['field']==field and request(f,'GET',endpoint('dish',sid))['data']['status']=='pending'


@pytest.mark.parametrize('path',['notes/18446744073709551615','submissions/restaurants/18446744073709551615','submissions/dishes/18446744073709551615'])
def test_missing_review_objects(review,path):
    request(review,'GET',path,status=404)
    for action in ('approve','reject'):
        data={'review_comment':'r'} if path.startswith('notes') and action=='reject' else {'review_note':'r'} if action=='reject' else payload('restaurant') if '/restaurants/' in path else {}
        request(review,'POST',path+'/'+action,json=data,status=404)


@pytest.mark.parametrize('action',['approve','reject','offline'])
@pytest.mark.parametrize('initial',['pending','approved','rejected','offline','deleted'])
def test_note_review_state_matrix_and_immutable_content(review,action,initial):
    f=review; paths=[note_upload(f) for _ in range(2)]; nid=create(f,paths)
    if initial!='pending': state(f,nid,'approved' if initial=='deleted' else initial,deleted=initial=='deleted')
    before=request(f,'GET',f'notes/{nid}')['data']
    allowed=(initial=='pending' and action in ('approve','reject')) or (initial=='approved' and action=='offline')
    result=request(f,'POST',f'notes/{nid}/{action}',json={'review_comment':' reason '} if action=='reject' else {},status=200 if allowed else 409)
    if allowed:
        value=result['data']; assert set(value)==AN
        for key in ('title','content','images','author','user_id','created_at','deleted_at'): assert value[key]==before[key]
        assert value['status']=={'approve':'approved','reject':'rejected','offline':'offline'}[action]
        assert value['reviewer_id']==f.admin_id and value['reviewed_at'].endswith('Z')
        assert value['review_comment']==(' reason ' if action=='reject' else None)
    else:
        assert result['error']['code']=='INVALID_STATE' and request(f,'GET',f'notes/{nid}')['data']==before


def test_note_real_review_visibility_offline_relationships_and_deleted_history(review):
    f=review; path=note_upload(f); nid=create(f,[path]); target,meta=stored(f).paths(path); before=(target.read_bytes(),meta.read_bytes())
    get(f,f'/api/notes/{nid}',status=404)
    approved=request(f,'POST',f'notes/{nid}/approve',json={})['data']
    assert set(approved)==AN and get(f,f'/api/notes/{nid}')['data']['content']==approved['content']
    mutate(f,'POST',nid,'like'); mutate(f,'POST',nid,'favorite')
    assert get(f,'/api/me/favorites',token=f.token,type='note')['meta']['total']==1
    request(f,'POST',f'notes/{nid}/offline',json={})
    assert counts(f,nid)==dict(community_note=1,community_note_image=1,note_like=1,note_favorite=1)
    assert get(f,'/api/notes')['meta']['total']==0 and get(f,'/api/me/favorites',token=f.token,type='note')['meta']['total']==0
    get(f,f'/api/notes/{nid}',status=404)
    assert get(f,'/api/me/notes',token=f.token)['data']['items'][0]['status']=='offline'
    assert before==(target.read_bytes(),meta.read_bytes())
    mutate(f,'DELETE',nid)
    historical=request(f,'GET',f'notes/{nid}')['data']
    assert historical['deleted_at'] is not None and historical['images']==[] and historical['reviewer_id']==f.admin_id
    assert request(f,'GET','notes',params={'status':'offline'})['meta']['total']==0
    assert not target.exists() and not meta.exists()


def test_admin_note_lists_all_statuses_full_fields_sorting_and_pagination(review):
    f=review; ids=[create(f,[note_upload(f)]) for _ in range(6)]
    for nid,status in zip(ids,['pending','pending','approved','rejected','offline','approved']): state(f,nid,status,deleted=nid==ids[-1])
    with f.engine.begin() as c: c.execute(update(f.m['community_note']).values(created_at=datetime(2026,12,1)))
    for status,expected in [('pending',ids[:2][::-1]),('approved',[ids[2]]),('rejected',[ids[3]]),('offline',[ids[4]])]:
        result=request(f,'GET','notes',params={'status':status})
        assert result['meta']['total']==len(expected)
        assert [r['note_id'] for r in result['data']['items']]==expected
        for r in result['data']['items']:
            assert set(r)==AN and set(r['author'])=={'user_id','nickname','avatar_url'}
            assert len(r['images'])==1 and set(r['images'][0])=={'image_id','image_path','sort_order'}
            assert 'like_count' not in r and 'is_favorited' not in r and 'openid' not in str(r)
    assert request(f,'GET','notes',params={'page_size':1})['data']['items'][0]['note_id']==ids[1]
    assert request(f,'GET','notes',params={'page_size':1,'page':2})['data']['items'][0]['note_id']==ids[0]
    result=request(f,'GET','notes',params={'page':10**30})
    assert result['data']['items']==[] and result['meta']['total']==2


@pytest.mark.parametrize('path,data',[
    ('submissions/restaurants/1/approve',{}),('submissions/restaurants/1/approve',{'latitude':'22','longitude':113}),
    ('submissions/restaurants/1/approve',{'latitude':True,'longitude':113}),('submissions/restaurants/1/approve',{'latitude':22,'longitude':None}),
    ('submissions/restaurants/1/approve',{'latitude':22,'longitude':113,'reviewer_id':1}),
    ('submissions/restaurants/1/approve',{'latitude':22,'longitude':113,'cover_image_path':'x'}),
    ('submissions/dishes/1/approve',{'dish_name':'x'}),('submissions/dishes/1/approve',{'image_path':'x'}),
    ('submissions/dishes/1/approve',{'initial_score':5}),('notes/1/approve',{'title':'x'}),
    ('notes/1/offline',{'status':'offline'}),('notes/1/reject',{'review_comment':' '}),
    ('notes/1/reject',{'review_comment':'x','user_id':1}),('submissions/restaurants/1/reject',{'review_note':''}),
    ('submissions/dishes/1/reject',{'review_note':'x'*501}),('submissions/dishes/1/approve',[]),
    ('notes/1/approve',[]),('notes/1/offline',None)])
def test_review_request_validation_blocks_extra_fields_and_bad_bodies(review,path,data):
    request(review,'POST',path,json=data,status=400)


@pytest.mark.parametrize('path',['submissions/restaurants/1/approve','submissions/dishes/1/approve','notes/1/approve','notes/1/offline'])
def test_review_request_body_is_required(review,path):
    request(review,'POST',path,status=400)


@pytest.mark.parametrize('source,old_accuracy,changes,expected',[
    ('synthetic',12.34,{'location_source':'admin_map_poi_search'},400),
    ('synthetic',12.34,{'location_source':'admin_map_poi_search','location_accuracy_m':None},200),
    ('synthetic',None,{'location_source':'admin_map_poi_search'},200),
    ('admin_map_poi_search',None,{'location_accuracy_m':0},400),
    ('admin_map_poi_search',None,{'location_accuracy_m':2},400),
    ('admin_map_poi_search',0,{'latitude':23,'longitude':114},400),
    ('admin_map_poi_search',2,{'latitude':23,'longitude':114,'location_accuracy_m':None},200),
    ('admin_map_poi_search',0,{'description':'unrelated'},200),
    ('admin_map_poi_search',2,{'location_source':'on_site_gps'},200),
    ('on_site_gps',None,{'location_accuracy_m':0},200),('on_site_gps',None,{'location_accuracy_m':2},200)])
def test_restaurant_patch_effective_poi_accuracy_narrow_fix(review,source,old_accuracy,changes,expected):
    f=review; rid=f.rs[0]
    with f.engine.begin() as c: c.execute(update(f.m['restaurant']).where(f.m['restaurant'].restaurant_id==rid).values(location_source=source,location_accuracy_m=old_accuracy))
    before=request(f,'GET',f'restaurants/{rid}')['data']
    result=request(f,'PATCH',f'restaurants/{rid}',json=changes,status=expected)
    after=request(f,'GET',f'restaurants/{rid}')['data']
    if expected==400:
        assert result['error']['details']['field']=='location_accuracy_m' and after==before
    else:
        assert all(after[k]==v for k,v in changes.items())
        if 'location_accuracy_m' not in changes: assert after['location_accuracy_m']==old_accuracy


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('fault',['formal_flush','review_flush','serialization','commit','query'])
def test_approval_fault_rolls_back_formal_submission_and_admin_last_used_under_file_lock(review,monkeypatch,kind,fault):
    f=review; sid,path=new_submission(f,kind,True); before=formal_count(f,kind)
    with f.engine.begin() as c:
        c.execute(update(f.m['admin_session']).where(f.m['admin_session'].token_hash==token_digest(f.admin_token)).values(last_used_at=datetime(2000,1,1)))
    events=[]; locked=LocalStorageService.locked; rollback=Session.rollback
    def fail(*args,**kwargs): raise RuntimeError('synthetic approval failure')
    @contextmanager
    def traced(self):
        with locked(self):
            events.append('file_enter')
            try: yield
            finally: events.append('file_exit')
    def rolled(self):
        events.append('rollback'); return rollback(self)
    with monkeypatch.context() as p:
        p.setattr(LocalStorageService,'locked',traced); p.setattr(Session,'rollback',rolled)
        if fault=='formal_flush': p.setattr(AdminReviewRepository,'refresh',fail)
        elif fault=='review_flush': p.setattr(AdminReviewRepository,'review',fail)
        elif fault=='serialization': p.setattr(AdminReviewService,'serialize',fail)
        elif fault=='commit': p.setattr(Session,'commit',fail)
        else:
            original=AdminReviewRepository.submission
            def invalid_query(self,*args,**kwargs):
                self.session.execute(text('SELECT nonexistent_review_column FROM restaurant_submission'))
                return original(self,*args,**kwargs)
            p.setattr(AdminReviewRepository,'submission',invalid_query)
        decide(f,kind,sid,status=500)
    assert events.index('file_enter')<events.index('rollback')<events.index('file_exit')
    assert formal_count(f,kind)==before
    with Session(f.engine) as s:
        row=s.get(f.m[kind+'_submission'],sid)
        assert row.status=='pending' and row.reviewer_id is None and getattr(row,'approved_'+kind+'_id') is None
        assert s.get(f.m['admin_session'],token_digest(f.admin_token)).last_used_at==datetime(2000,1,1)
    assert stored(f).paths(path)[0].exists()


@pytest.mark.parametrize('operation',['reject_submission','approve_note','reject_note','offline_note'])
@pytest.mark.parametrize('fault',['flush','serialization','commit'])
def test_dependency_managed_review_failures_rollback(review,monkeypatch,operation,fault):
    f=review
    if operation=='reject_submission':
        sid,_=new_submission(f,'restaurant'); path=endpoint('restaurant',sid,'reject'); data={'review_note':'r'}
        model=f.m['restaurant_submission']; before=request(f,'GET',endpoint('restaurant',sid))['data']
    else:
        sid=create(f); action=operation.split('_')[0]
        if action=='offline': state(f,sid)
        path=f'notes/{sid}/{action}'; data={'review_comment':'r'} if action=='reject' else {}
        model=f.m['community_note']; before=request(f,'GET',f'notes/{sid}')['data']
    def fail(*args,**kwargs): raise RuntimeError('synthetic review failure')
    with monkeypatch.context() as p:
        if fault=='flush': p.setattr(AdminReviewRepository,'refresh',fail)
        elif fault=='serialization': p.setattr(AdminReviewService,'serialize',fail)
        else: p.setattr(Session,'commit',fail)
        request(f,'POST',path,json=data,status=500)
    with Session(f.engine) as s:
        row=s.get(model,sid)
        assert row.status==before['status'] and row.reviewer_id==before['reviewer_id']


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('actions',[('approve','approve'),('approve','reject'),('reject','reject')])
def test_two_admin_submission_reviews_serialize_to_one_transition(review,monkeypatch,kind,actions):
    f=review; sid,_=new_submission(f,kind); before=formal_count(f,kind)
    ready,release,attempted=Event(),Event(),Event(); first_session=None
    original=AdminReviewRepository.submission; file_lock=LocalStorageService.locked
    def held(self,*args,**kwargs):
        nonlocal first_session
        if kwargs.get('lock'):
            if first_session is not None and self.session is not first_session: attempted.set()
            row=original(self,*args,**kwargs)
            if first_session is None:
                first_session=self.session; ready.set(); assert release.wait(10)
            return row
        return original(self,*args,**kwargs)
    @contextmanager
    def observed_file(self):
        if ready.is_set(): attempted.set()
        with file_lock(self): yield
    with second_admin(f) as (_,token), ThreadPoolExecutor(max_workers=2) as pool:
        with monkeypatch.context() as p:
            p.setattr(AdminReviewRepository,'submission',held); p.setattr(LocalStorageService,'locked',observed_file)
            first=pool.submit(lambda:decide(f,kind,sid,actions[0]))
            assert ready.wait(5)
            second=pool.submit(lambda:decide(f,kind,sid,actions[1],token=token,status=409))
            try: assert attempted.wait(5) and not second.done()
            finally: release.set()
            first.result(timeout=15); second.result(timeout=15)
    assert formal_count(f,kind)==before+(actions[0]=='approve')
    assert request(f,'GET',endpoint(kind,sid))['data']['status']==('approved' if actions[0]=='approve' else 'rejected')


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_disabled_submitter_does_not_change_submitted_content_reviewability(review,kind):
    f=review; sid,path=new_submission(f,kind,True)
    with f.engine.begin() as c: c.execute(update(f.m['app_user']).where(f.m['app_user'].user_id==f.uid).values(status='disabled'))
    result=decide(f,kind,sid)['data']
    assert result['submission']['status']=='approved' and result[kind][image_field(kind)]==path


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_approval_shared_session_and_commit_order_no_nested_leases(review,monkeypatch,kind):
    f=review; sid,_=new_submission(f,kind,True); lock=LocalStorageService.locked; commit=Session.commit
    events=[]; active=False; session_id=None; original=AdminReviewRepository.submission
    @contextmanager
    def traced(self):
        nonlocal active
        assert not active
        with lock(self):
            active=True; events.append('file_enter')
            try: yield
            finally: active=False; events.append('file_exit')
    def locked_submission(self,*args,**kwargs):
        nonlocal session_id
        if kwargs.get('lock'):
            assert active; session_id=id(self.session); events.append('business_lock')
        return original(self,*args,**kwargs)
    def committed(self):
        if session_id==id(self): events.append('commit_in_file' if active else 'dependency_commit')
        return commit(self)
    def forbidden(*args,**kwargs): raise AssertionError('controlled inheritance must not acquire a new upload lease/archive')
    with monkeypatch.context() as p:
        p.setattr(LocalStorageService,'locked',traced)
        p.setattr(LocalStorageService,'reference_lease',forbidden)
        p.setattr(LocalStorageService,'mark_upload_attached',forbidden)
        p.setattr(AdminReviewRepository,'submission',locked_submission)
        p.setattr(Session,'commit',committed)
        decide(f,kind,sid)
    assert events==['file_enter','business_lock','commit_in_file','file_exit','dependency_commit']


def test_approval_unexpected_error_response_and_logs_do_not_leak(review,monkeypatch,caplog):
    f=review; sid,_=new_submission(f,'restaurant')
    marker='synthetic-private-sql-password-image-path'
    def fail(*args,**kwargs): raise RuntimeError(marker)
    with monkeypatch.context() as p:
        p.setattr(AdminReviewRepository,'formal',fail)
        response=decide(f,'restaurant',sid,status=500)
    combined=str(response)+caplog.text
    assert marker not in combined and f.admin_token not in combined and f.token not in combined
    assert 'password_hash' not in combined and 'openid' not in combined


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_pending_with_already_assigned_formal_id_is_not_reviewed_twice(review,kind):
    f=review; sid,_=new_submission(f,kind); before=formal_count(f,kind); model=f.m[kind+'_submission']
    with f.engine.begin() as c:
        c.execute(update(model).where(model.submission_id==sid).values(**{'approved_'+kind+'_id':f.rs[0] if kind=='restaurant' else f.ds[0]}))
    for action in ('approve','reject'): decide(f,kind,sid,action,status=409)
    assert formal_count(f,kind)==before


@pytest.mark.parametrize('kind',['restaurant','dish'])
def test_inheritance_cannot_use_other_submitters_real_upload(review,kind):
    f=review; sid,_=new_submission(f,kind); foreign=upload(f,kind,token=f.other_token)
    service=stored(f); before=[p.read_bytes() for p in service.paths(foreign)]; model=f.m[kind+'_submission']
    with f.engine.begin() as c: c.execute(update(model).where(model.submission_id==sid).values(**{image_field(kind):foreign}))
    decide(f,kind,sid,status=400)
    assert before==[p.read_bytes() for p in service.paths(foreign)]
    assert request(f,'GET',endpoint(kind,sid))['data']['status']=='pending'


@pytest.mark.parametrize('field',['restaurant_id','category_id'])
def test_active_reference_missing_record_uses_existing_error(review,field):
    from app.core.errors import APIError
    f=review
    with Session(f.engine) as s:
        with pytest.raises(APIError) as caught:
            AdminReviewRepository(s).require_active_reference(field,18446744073709551615 if field=='restaurant_id' else 4294967295)
        assert caught.value.status_code==400 and caught.value.details=={'field':field}
