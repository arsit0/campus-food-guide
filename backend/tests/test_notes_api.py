from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import Event, current_thread
import json

import jwt
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.cli import cleanup_uploads
from app.core.config import get_settings
from app.main import app
from app.repositories.note_repository import NoteRepository
from app.services.note_service import NoteService
from app.services.note_image_deletions import NoteImageDeletions
from app.services.storage_service import LocalStorageService
from test_admin_auth_api import admin_db, bearer, error, pytestmark
from test_admin_management_api import management
from test_submissions_api import submissions
from test_auth_unit import KEY
from test_upload_unit import image_bytes

PUBLIC=set('note_id title content created_at author images like_count is_liked is_favorited'.split())
OWN=PUBLIC|set('status review_comment reviewed_at deleted_at'.split())


@pytest.fixture
def notes(submissions):
    f=submissions; f.name='be07_'+f.name
    try: yield f
    finally:
        with f.engine.begin() as conn:
            note=f.m['community_note']; ids=select(note.note_id).where(note.user_id.in_([f.uid,f.other_id,f.admin_id]))
            for table in ('community_note_image','note_like','note_favorite'):
                model=f.m[table]
                conn.execute(model.__table__.delete().where(model.note_id.in_(ids)))
            conn.execute(note.__table__.delete().where(note.user_id.in_([f.uid,f.other_id,f.admin_id])))


def storage(f): return LocalStorageService(f.settings)


def upload(f,token=None,purpose='note_image'):
    response=f.client.post('/api/uploads/images',headers=bearer(token or f.token),data={'purpose':purpose},
                           files={'file':('synthetic.png',image_bytes(),'image/png')})
    assert response.status_code==200,response.text
    return response.json()['data']['image_path']


def create(f,paths=None,token=None,**changes):
    payload=dict(title=f.name,content=' full original content ')
    if paths is not None: payload['image_paths']=paths
    response=f.client.post('/api/notes',headers=bearer(token or f.token),json=payload|changes)
    assert response.status_code==200,response.text
    return response.json()['data']['note_id']


def state(f,note_id,status='approved',deleted=False):
    with f.engine.begin() as conn:
        conn.execute(update(f.m['community_note']).where(f.m['community_note'].note_id==note_id).values(
            status=status,reviewer_id=f.admin_id,review_comment='synthetic review',reviewed_at=datetime(2026,12,12,2),
            deleted_at=datetime(2026,12,12,3) if deleted else None))


def get(f,path,token=None,status=200,**params):
    response=f.client.get(path,headers={} if token is None else bearer(token),params=params)
    assert response.status_code==status,response.text
    return response.json()


def mutate(f,method,note_id,action='',token=None,status=200,**kwargs):
    response=f.client.request(method,f'/api/notes/{note_id}'+('/'+action if action else ''),
                              headers=bearer(token or f.token),**kwargs)
    assert response.status_code==status,response.text
    return response.json()


def counts(f,note_id=None):
    with Session(f.engine) as session:
        result={}
        for name in ('community_note','community_note_image','note_like','note_favorite'):
            model=f.m[name]
            query=select(func.count()).select_from(model)
            if note_id is not None: query=query.where(model.note_id==note_id)
            elif name=='community_note': query=query.where(model.user_id.in_([f.uid,f.other_id]))
            result[name]=session.scalar(query)
        return result


@pytest.mark.parametrize('n',[0,1,9])
def test_publish_pending_images_order_and_privacy(notes,n):
    f=notes; paths=[upload(f) for _ in range(n)]
    nid=create(f,paths,title='  title preserved  ',content='中'*21845)
    with Session(f.engine) as session:
        row=session.get(f.m['community_note'],nid)
        assert row.user_id==f.uid and row.status=='pending' and row.title=='  title preserved  '
        assert row.reviewer_id is row.review_comment is row.reviewed_at is row.deleted_at is None
    assert get(f,'/api/notes')['meta']['total']==0
    assert get(f,f'/api/notes/{nid}',token=f.token,status=404)['error']['code']=='NOT_FOUND'
    mine=get(f,'/api/me/notes',token=f.token)['data']['items'][0]
    assert set(mine)==OWN and mine['status']=='pending' and mine['deleted_at'] is None
    assert mine['content']=='中'*21845 and mine['like_count']==0 and not mine['is_liked'] and not mine['is_favorited']
    assert mine['author']==dict(user_id=f.uid,nickname=mine['author']['nickname'],avatar_url=None)
    assert [i['image_path'] for i in mine['images']]==paths
    assert [i['sort_order'] for i in mine['images']]==list(range(1,n+1))
    assert all(set(i)=={'image_id','image_path','sort_order'} for i in mine['images'])
    assert all(storage(f).read_manifest(p)[2]['status']=='attached' for p in paths)
    assert mine['created_at'].endswith('Z')
    state(f,nid)
    public=get(f,f'/api/notes/{nid}')['data']
    assert set(public)==PUBLIC and public['images']==mine['images'] and public['content']==mine['content']
    assert not public['is_liked'] and not public['is_favorited']
    assert 'openid' not in str(public) and 'favorite_count' not in public


@pytest.mark.parametrize('change',[{'title':''},{'content':'  '},{'title':1},{'image_paths':None},
    {'image_paths':['a']*2},{'image_paths':[str(i) for i in range(10)]},{'image_paths':[3]},
    {'user_id':2},{'status':'approved'},{'topics':[]},{'restaurant_id':1},{'dish_id':1},
    {'reviewer_id':1},{'review_comment':'fake'},{'deleted_at':None}])
def test_note_request_whitelist(notes,change):
    f=notes
    response=f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c')|change)
    error(response,400,'VALIDATION_ERROR')
    assert counts(f)['community_note']==0


def test_zero_images_avoids_storage_and_edit_is_unavailable(notes,monkeypatch):
    f=notes
    def forbidden(*args): raise AssertionError('zero-image creation must not construct storage')
    with monkeypatch.context() as patch:
        patch.setattr('app.api.notes.LocalStorageService',forbidden)
        nid=create(f)
    assert f.client.patch(f'/api/notes/{nid}',headers=bearer(f.token),json={'title':'edit'}).status_code==405
    assert f.client.get('/api/me/likes',headers=bearer(f.token)).status_code==404


@pytest.mark.parametrize('status',['pending','rejected','offline','approved'])
@pytest.mark.parametrize('deleted',[False,True])
def test_visibility_own_isolation_and_status_fields(notes,status,deleted):
    f=notes; nid=create(f); state(f,nid,status,deleted)
    get(f,f'/api/notes/{nid}',token=f.token,status=200 if status=='approved' and not deleted else 404)
    assert get(f,'/api/notes')['meta']['total']==(1 if status=='approved' and not deleted else 0)
    mine=get(f,'/api/me/notes',token=f.token)
    assert mine['meta']['total']==(0 if deleted else 1)
    if not deleted:
        item=mine['data']['items'][0]
        assert item['status']==status and item['review_comment']=='synthetic review' and item['reviewed_at'].endswith('Z')
    assert get(f,'/api/me/notes',token=f.other_token)['meta']['total']==0


def test_like_favorite_idempotence_and_public_counts(notes):
    f=notes; nid=create(f); state(f,nid)
    for _ in range(2):
        assert mutate(f,'POST',nid,'like')['data']==dict(note_id=nid,is_liked=True,like_count=1)
        assert mutate(f,'POST',nid,'favorite')['data']==dict(is_favorited=True)
    assert mutate(f,'POST',nid,'like',token=f.other_token)['data']['like_count']==2
    assert get(f,f'/api/notes/{nid}',token=f.token)['data']['is_liked']
    assert get(f,f'/api/notes/{nid}',token=f.token)['data']['is_favorited']
    other=get(f,f'/api/notes/{nid}',token=f.other_token)['data']
    assert other['is_liked'] and not other['is_favorited']
    assert get(f,f'/api/notes/{nid}')['data']['like_count']==2
    assert not get(f,f'/api/notes/{nid}')['data']['is_liked']
    for _ in range(2):
        assert mutate(f,'DELETE',nid,'like')['data']==dict(note_id=nid,is_liked=False,like_count=1)
        assert mutate(f,'DELETE',nid,'favorite')['data']==dict(is_favorited=False)
    assert counts(f,nid)['note_like']==1 and counts(f,nid)['note_favorite']==0


@pytest.mark.parametrize('status',['pending','rejected','offline','deleted','missing'])
def test_interactions_reject_invisible_notes(notes,status):
    f=notes; nid=create(f); state(f,nid,'approved' if status=='deleted' else 'pending' if status=='missing' else status,status=='deleted')
    if status=='missing': nid=18446744073709551615
    for method in ('POST','DELETE'):
        for action in ('like','favorite'):
            assert mutate(f,method,nid,action,status=404)['error']['code']=='NOT_FOUND'


@pytest.mark.parametrize('mode',['missing','invalid','expired','admin','disabled','role'])
def test_authentication_on_public_and_private_routes(notes,mode):
    f=notes; nid=create(f); state(f,nid)
    headers=bearer(f.token); status,code=401,'AUTH_INVALID'
    if mode=='missing': headers={}; code='AUTH_REQUIRED'
    if mode=='invalid': headers=bearer('forged')
    if mode=='expired':
        claims=jwt.decode(f.token,KEY,algorithms=['HS256'],options={'verify_signature':False})
        claims['iat']-=604801; claims['exp']-=604801
        headers=bearer(jwt.encode(claims,KEY,algorithm='HS256')); code='AUTH_EXPIRED'
    if mode=='admin': headers=bearer(f.admin_token); status,code=403,'FORBIDDEN'
    if mode in ('disabled','role'):
        with f.engine.begin() as conn:
            conn.execute(update(f.m['app_user']).where(f.m['app_user'].user_id==f.uid).values(**(
                {'status':'disabled'} if mode=='disabled' else {'role':'admin'})))
        status,code=403,'ACCOUNT_DISABLED' if mode=='disabled' else 'FORBIDDEN'
    private=[('POST','/api/notes',{'title':'t','content':'c'}),('GET','/api/me/notes',None),
        ('DELETE',f'/api/notes/{nid}',None),('GET','/api/me/favorites?type=note',None)]
    private += [(method,f'/api/notes/{nid}/{action}',None) for method in ('POST','DELETE') for action in ('like','favorite')]
    for method,path,payload in private:
        error(f.client.request(method,path,headers=headers,json=payload),status,code)
    for path in ('/api/notes',f'/api/notes/{nid}'):
        response=f.client.get(path,headers=headers)
        if mode=='missing': assert response.status_code==200
        else: error(response,status,code)


@pytest.mark.parametrize('path',['/api/notes/0','/api/notes/-1','/api/notes/18446744073709551616',
    '/api/notes?page=0','/api/me/notes?page_size=101','/api/notes?page_size=0','/api/notes?page=x'])
def test_note_path_and_query_bounds(notes,path):
    error(notes.client.get(path,headers=bearer(notes.token)),400,'VALIDATION_ERROR')


def test_lists_pagination_favorite_order_snapshot_and_no_n_plus_one(notes,monkeypatch):
    f=notes; ids=[create(f,content='c'+str(i)) for i in range(5)]
    for nid in ids: state(f,nid)
    with f.engine.begin() as conn:
        conn.execute(update(f.m['community_note']).where(f.m['community_note'].note_id.in_(ids)).values(created_at=datetime(2026,12,12)))
    assert [x['note_id'] for x in get(f,'/api/notes',page_size=2)['data']['items']]==ids[::-1][:2]
    assert [x['note_id'] for x in get(f,'/api/notes',page_size=2,page=2)['data']['items']]==ids[::-1][2:4]
    assert get(f,'/api/notes',page=10**50)['data']['items']==[]
    for nid in ids: mutate(f,'POST',nid,'favorite')
    favorite = f.m['note_favorite']
    # Pin the entire tie group. No DB-generated timestamp competes with the next day.
    with f.engine.begin() as conn:
        conn.execute(update(favorite).where(favorite.user_id == f.uid, favorite.note_id.in_(ids))
                     .values(created_at=datetime(2026, 12, 12, 23, 59, 59)))
    state(f,ids[2],'offline')
    result=get(f,'/api/me/favorites',token=f.token,type='note',page_size=2)
    assert result['meta']['total']==4 and result['meta']['total_pages']==2
    assert [x['note_id'] for x in result['data']['items']]==[ids[4],ids[3]]
    assert all(set(x)==PUBLIC for x in result['data']['items'])
    second = get(f, '/api/me/favorites', token=f.token, type='note', page_size=2, page=2)
    assert [x['note_id'] for x in second['data']['items']] == [ids[1], ids[0]]
    latest = datetime(2026, 12, 13)
    first_key = (favorite.user_id == f.uid, favorite.note_id == ids[0])
    with f.engine.begin() as conn:
        assert conn.scalar(text('SELECT COUNT(*) FROM note_favorite WHERE user_id=:uid'),{'uid':f.uid})==5
        conn.execute(update(favorite).where(*first_key).values(created_at=latest))
    assert get(f,'/api/me/favorites',token=f.token,type='note',page_size=1)['data']['items'][0]['note_id']==ids[0]
    mutate(f,'POST',ids[0],'favorite')  # Idempotent favorite does not reset its sort timestamp.
    with f.engine.connect() as conn:
        assert conn.scalar(select(favorite.created_at).where(*first_key)) == latest
    assert get(f,'/api/me/favorites',token=f.token,type='note',page_size=1)['data']['items'][0]['note_id']==ids[0]
    for size in (1,100):
        f.sql.clear(); get(f,'/api/notes',token=f.token,page_size=size)
        assert len([s for s in f.sql if s.lstrip().upper().startswith('SELECT ')])<=7
    hydrate=NoteRepository.hydrate; injected=False
    def update_after_page(self,rows,user_id,**kwargs):
        nonlocal injected
        if not injected:
            injected=True
            with f.engine.begin() as conn:
                conn.execute(update(f.m['community_note']).where(f.m['community_note'].note_id==ids[4]).values(content='later'))
        return hydrate(self,rows,user_id,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(NoteRepository,'hydrate',update_after_page)
        assert get(f,f'/api/notes/{ids[4]}')['data']['content']=='c4'
    assert get(f,f'/api/notes/{ids[4]}')['data']['content']=='later'


@pytest.mark.parametrize('case',['other_user','admin','purpose','missing_manifest','bad_manifest','missing_file','size','sha256','attached','referenced','query'])
def test_batch_invalid_member_never_publishes_or_archives_first(notes,monkeypatch,case):
    f=notes; first=upload(f)
    bad=upload(f,token=f.other_token) if case=='other_user' else upload(f,token=f.admin_token,purpose='dish_image') if case=='admin' else upload(f,purpose='dish_image') if case=='purpose' else upload(f)
    service=storage(f); target,meta=service.paths(bad)
    if case=='missing_manifest': meta.unlink()
    if case=='bad_manifest': meta.write_text('{}',encoding='utf-8')
    if case=='missing_file': target.unlink()
    if case=='size': target.write_bytes(target.read_bytes()+b'x')
    if case=='sha256':
        data=target.read_bytes(); target.write_bytes(bytes([data[0]^1])+data[1:])
    if case=='attached': service.mark_upload_attached(bad)
    existing=None
    if case=='referenced':
        existing=create(f)
        with f.engine.begin() as conn:
            conn.execute(f.m['community_note_image'].__table__.insert().values(note_id=existing,image_path=bad,sort_order=1))
    scalar=Session.scalar
    def failed_query(self,statement,*args,**kwargs):
        if str(statement).startswith('SELECT 1 FROM restaurant WHERE cover_image_path=:path'):
            return scalar(self,text('SELECT be07_missing_column FROM restaurant'))
        return scalar(self,statement,*args,**kwargs)
    status=403 if case in ('other_user','admin','purpose') else 409 if case=='referenced' else 500 if case=='query' else 400
    before=meta.read_bytes() if meta.exists() else None
    with monkeypatch.context() as patch:
        if case=='query': patch.setattr(Session,'scalar',failed_query)
        response=f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c',image_paths=[first,bad]))
    error(response,status,{403:'FORBIDDEN',409:'CONFLICT',500:'INTERNAL_ERROR',400:'VALIDATION_ERROR'}[status])
    assert counts(f)['community_note']==(1 if existing else 0)
    assert counts(f)['community_note_image']==(1 if existing else 0)
    assert service.read_manifest(first)[2]['status']=='temporary'
    assert (meta.read_bytes() if meta.exists() else None)==before


@pytest.mark.parametrize('n',[0,2])
@pytest.mark.parametrize('stage',['flush','serialize','commit'])
def test_publish_transaction_failure_rolls_back_inside_batch(notes,monkeypatch,n,stage):
    f=notes; paths=[upload(f) for _ in range(n)]
    locked,rollback,write=LocalStorageService.locked,Session.rollback,NoteRepository.create
    held=False; observed=[]
    @contextmanager
    def tracked(self):
        nonlocal held
        with locked(self):
            held=True
            try: yield
            finally: held=False
    def fail(*args,**kwargs): raise RuntimeError('synthetic note publication failure')
    def flushed(self,*args):
        result=write(self,*args)
        assert counts(f)['community_note']==0 and counts(f)['community_note_image']==0
        fail()
    def rolled(self): observed.append(held); return rollback(self)
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'locked',tracked)
        patch.setattr(Session,'rollback',rolled)
        if stage=='flush': patch.setattr(NoteRepository,'create',flushed)
        elif stage=='serialize': patch.setattr(NoteService,'created',staticmethod(fail))
        else: patch.setattr(Session,'commit',fail)
        response=f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c',image_paths=paths))
    error(response,500,'INTERNAL_ERROR')
    assert observed and observed[0]==bool(n)
    assert counts(f)['community_note']==counts(f)['community_note_image']==0
    assert all(storage(f).read_manifest(p)[2]['status']=='temporary' for p in paths)


@pytest.mark.parametrize('failure',['manifest','integrity'])
def test_partial_archive_failure_preserves_all_rows_and_cleanup_recovers(notes,monkeypatch,failure):
    f=notes; paths=[upload(f) for _ in range(3)]; service=storage(f)
    write,commit=LocalStorageService.write_manifest,Session.commit; attached=0
    original_bytes=service.paths(paths[1])[0].read_bytes()
    def fail_manifest(self,path,value):
        nonlocal attached
        if value['status']=='attached':
            attached+=1
            if attached==2: raise OSError('synthetic second manifest failure')
        return write(self,path,value)
    def corrupt_after_commit(self):
        result=commit(self)
        service.paths(paths[1])[0].write_bytes(b'damaged')
        return result
    with monkeypatch.context() as patch:
        if failure=='manifest': patch.setattr(LocalStorageService,'write_manifest',fail_manifest)
        else: patch.setattr(Session,'commit',corrupt_after_commit)
        response=f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c',image_paths=paths))
    error(response,500,'INTERNAL_ERROR')
    assert counts(f)['community_note']==1 and counts(f)['community_note_image']==3
    assert [service.read_manifest(p)[2]['status'] for p in paths]==['attached','temporary','temporary']
    response=f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c',image_paths=[paths[2]]))
    error(response,409,'CONFLICT')
    if failure=='integrity':
        with Session(f.engine) as session: assert service.cleanup(session,apply=True)['errors']==1
        assert service.read_manifest(paths[1])[2]['status']=='temporary'
        service.paths(paths[1])[0].write_bytes(original_bytes)
    with Session(f.engine) as session: assert service.cleanup(session,apply=True)['errors']==0
    assert all(service.read_manifest(p)[2]['status']=='attached' for p in paths)
    with Session(f.engine) as session:
        rows = session.execute(text('SELECT image_id,note_id,image_path FROM community_note_image '
                                    'WHERE note_id IN (SELECT note_id FROM community_note WHERE user_id=:uid)'),
                               {'uid': f.uid}).all()
    assert len(rows) == len(paths)
    for row in rows:
        value = service.read_manifest(row.image_path)[2]
        assert value['manifest_version'] == 2 and value['binding'] == dict(
            resource_type='community_note_image', resource_id=row.image_id, parent_id=row.note_id)


def test_batch_single_file_lock_all_validation_commit_then_archive_with_cleanup(notes,monkeypatch):
    f=notes; paths=[upload(f) for _ in range(3)]; service=storage(f)
    for p in paths:
        _,meta,value=service.read_manifest(p); value['uploaded_at']='2020-01-01T00:00:00Z'; service.write_manifest(meta,value)
    lock,validate,user,write,serialize,commit,archive=(LocalStorageService.locked,LocalStorageService._validate,
        NoteRepository.require_user,NoteRepository.create,NoteService.created,Session.commit,LocalStorageService.write_manifest)
    trace=[]; held=set(); session_seen=None; attempted=Event(); entered=Event(); future=None
    @contextmanager
    def tracked_lock(self):
        ident=current_thread().ident; cleanup=current_thread().name.startswith('be07-cleanup')
        assert ident not in held,'nested global file lock'
        if cleanup: attempted.set()
        with lock(self):
            held.add(ident)
            if cleanup: entered.set()
            else: trace.append('lock')
            try: yield
            finally:
                held.remove(ident)
                if not cleanup: trace.append('unlock')
    def validated(self,*args): trace.append('validate'); return validate(self,*args)
    def checked(self,user_id):
        nonlocal session_seen
        assert current_thread().ident in held
        session_seen=self.session; trace.append('user'); return user(self,user_id)
    def cleanup():
        with Session(f.engine) as session: return service.cleanup(session,apply=True)
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='be07-cleanup') as pool:
        def written(self,*args):
            nonlocal future
            result=write(self,*args); trace.append('insert')
            future=pool.submit(cleanup)
            assert attempted.wait(5) and not entered.wait(.1)
            assert counts(f)['community_note']==0
            return result
        def serialized(record): trace.append('serialize'); return serialize(record)
        def committed(self):
            assert self is session_seen and current_thread().ident in held
            trace.append('commit'); return commit(self)
        def archived(self,path,value):
            if value['status']=='attached': trace.append('archive')
            return archive(self,path,value)
        with monkeypatch.context() as patch:
            for cls,name,func in [(LocalStorageService,'locked',tracked_lock),(LocalStorageService,'_validate',validated),
                (NoteRepository,'require_user',checked),(NoteRepository,'create',written),(Session,'commit',committed),
                (LocalStorageService,'write_manifest',archived)]: patch.setattr(cls,name,func)
            patch.setattr(NoteService,'created',staticmethod(serialized))
            create(f,paths)
            assert future.result(timeout=15)==dict(candidates=0,deleted=0,repaired=0,errors=0)
    assert trace==['lock']+['validate']*3+['user','insert','serialize','commit']+['archive']*3+['unlock']


def test_like_count_current_read_and_concurrent_idempotence(notes,monkeypatch):
    f=notes; nid=create(f); state(f,nid)
    locked=NoteRepository.locked_note; injected=False
    def insert_after_snapshot(self,note_id):
        nonlocal injected
        if not injected:
            injected=True
            assert self.session.scalar(text('SELECT COUNT(*) FROM note_like WHERE note_id=:id'),{'id':nid})==0
            with f.engine.begin() as conn:
                conn.execute(f.m['note_like'].__table__.insert().values(note_id=nid,user_id=f.other_id))
            assert self.session.scalar(text('SELECT COUNT(*) FROM note_like WHERE note_id=:id'),{'id':nid})==0
        return locked(self,note_id)
    with monkeypatch.context() as patch:
        patch.setattr(NoteRepository,'locked_note',insert_after_snapshot)
        assert mutate(f,'POST',nid,'like')['data']['like_count']==2
    with ThreadPoolExecutor(max_workers=4) as pool:
        values=list(pool.map(lambda _:mutate(f,'POST',nid,'like')['data']['like_count'],range(4)))
    assert values==[2]*4 and counts(f,nid)['note_like']==2


@pytest.mark.parametrize('action',['like','favorite','delete'])
def test_empty_operation_bodies_reject_forged_identity(notes,action):
    f=notes; nid=create(f); state(f,nid)
    for method in (('DELETE',) if action=='delete' else ('POST','DELETE')):
        assert mutate(f,method,nid,'' if action=='delete' else action,status=400,json={'user_id':f.other_id})['error']['code']=='VALIDATION_ERROR'
    assert counts(f,nid)==dict(community_note=1,community_note_image=0,note_like=0,note_favorite=0)


@pytest.mark.parametrize('action',['publish','like','delete'])
@pytest.mark.parametrize('change',['status','role'])
def test_write_rechecks_identity_after_initial_auth(notes,monkeypatch,action,change):
    f=notes; path=upload(f); nid=create(f,[path]); state(f,nid)
    unused=upload(f) if action=='publish' else None
    require=NoteRepository.require_user
    def changed(self,user_id):
        with f.engine.begin() as conn:
            conn.execute(update(f.m['app_user']).where(f.m['app_user'].user_id==user_id).values(**{change:'disabled' if change=='status' else 'admin'}))
        return require(self,user_id)
    with monkeypatch.context() as patch:
        patch.setattr(NoteRepository,'require_user',changed)
        response=(f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c',image_paths=[unused]))
                  if action=='publish' else f.client.request('POST' if action=='like' else 'DELETE',
                      f'/api/notes/{nid}'+('/like' if action=='like' else ''),headers=bearer(f.token)))
    error(response,403,'ACCOUNT_DISABLED' if change=='status' else 'FORBIDDEN')
    assert counts(f)['community_note']==1 and counts(f,nid)['community_note_image']==1
    assert counts(f,nid)['note_like']==0
    if unused: assert storage(f).read_manifest(unused)[2]['status']=='temporary'


@pytest.mark.parametrize('action',['like','favorite'])
@pytest.mark.parametrize('stage',['write','commit'])
def test_interaction_failure_has_no_partial_relation(notes,monkeypatch,action,stage):
    f=notes; nid=create(f); state(f,nid); write=NoteRepository.interact
    def fail(*args,**kwargs): raise RuntimeError('synthetic interaction failure')
    def after_write(self,*args): write(self,*args); fail()
    with monkeypatch.context() as patch:
        patch.setattr(NoteRepository,'interact',after_write) if stage=='write' else patch.setattr(Session,'commit',fail)
        mutate(f,'POST',nid,action,status=500)
    assert counts(f,nid)['note_like']==counts(f,nid)['note_favorite']==0
    mutate(f,'POST',nid,action)
    assert counts(f,nid)['note_like' if action=='like' else 'note_favorite']==1


@pytest.mark.parametrize('reference_table',['restaurant','dish','restaurant_submission','dish_submission','community_note_image'])
def test_batch_shared_session_five_references_are_current_reads(notes,monkeypatch,reference_table):
    f=notes; path=upload(f); existing=create(f,token=f.other_token)
    field='cover_image_path' if reference_table in ('restaurant','restaurant_submission') else 'image_path'
    batch=LocalStorageService.batch_reference_lease
    @contextmanager
    def inserted_after_snapshot(self,paths,owner_type,owner_id,purpose,*,session):
        query=text(f'SELECT COUNT(*) FROM {reference_table} WHERE {field}=:path')
        assert session.scalar(query,{'path':path})==0
        with f.engine.begin() as conn:
            if reference_table in ('restaurant','dish'):
                model=f.m[reference_table]; key=model.restaurant_id if reference_table=='restaurant' else model.dish_id
                conn.execute(update(model).where(key==(f.rs[0] if reference_table=='restaurant' else f.ds[0])).values(**{field:path}))
            elif reference_table in ('restaurant_submission','dish_submission'):
                values=(dict(name='synthetic',address='test') if reference_table=='restaurant_submission' else
                        dict(restaurant_id=f.rs[0],category_id=f.cats[0],dish_name='synthetic'))
                conn.execute(f.m[reference_table].__table__.insert().values(**values,**{field:path},user_id=f.uid))
            else:
                conn.execute(f.m['community_note_image'].__table__.insert().values(note_id=existing,image_path=path,sort_order=1))
        assert session.scalar(query,{'path':path})==0
        with batch(self,paths,owner_type,owner_id,purpose,session=session) as image_ids: yield image_ids
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'batch_reference_lease',inserted_after_snapshot)
        response=f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c',image_paths=[path]))
    error(response,409,'CONFLICT')
    assert counts(f)['community_note']==1 and storage(f).read_manifest(path)[2]['status']=='temporary'


def test_concurrent_batch_binding_after_commit_archive_failure(notes,monkeypatch):
    f=notes; paths=[upload(f) for _ in range(2)]; attempted=Event(); first_session=None; future=None
    batch,write=LocalStorageService.batch_reference_lease,LocalStorageService.write_manifest
    @contextmanager
    def tracked(self,*args,**kwargs):
        nonlocal first_session
        if first_session is None: first_session=kwargs['session']
        else: assert kwargs['session'] is not first_session; attempted.set()
        with batch(self,*args,**kwargs) as image_ids: yield image_ids
    with ThreadPoolExecutor(max_workers=1) as pool:
        def archive_failure(self,path,value):
            nonlocal future
            if value['status']=='attached':
                future=pool.submit(lambda:f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='second',content='c',image_paths=paths)))
                assert attempted.wait(5) and not future.done()
                raise OSError('synthetic first archive failure')
            return write(self,path,value)
        with monkeypatch.context() as patch:
            patch.setattr(LocalStorageService,'batch_reference_lease',tracked)
            patch.setattr(LocalStorageService,'write_manifest',archive_failure)
            error(f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='first',content='c',image_paths=paths)),500,'INTERNAL_ERROR')
            error(future.result(timeout=15),409,'CONFLICT')
    assert counts(f)['community_note']==1 and counts(f)['community_note_image']==2
    with Session(f.engine) as session: assert storage(f).cleanup(session,apply=True)['repaired']==2
