from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from threading import Event

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.repositories.admin_auth_repository import AdminAuthRepository
from app.repositories.admin_review_repository import AdminReviewRepository
from app.repositories.note_repository import NoteRepository
from app.services.admin_auth_service import AdminAuthService
from app.services.storage_service import LocalStorageService
from test_admin_auth_api import admin_db, bearer, pytestmark
from test_admin_management_api import management
from test_submissions_api import submissions, submit, body, upload, stored
from test_notes_api import notes, create, state, mutate, counts, upload as note_upload
from test_admin_review_api import review, request, decide, new_submission, endpoint, second_admin, formal_count


@pytest.mark.parametrize('first_action',['review','delete'])
def test_note_review_and_user_deletion_both_lock_orders(review,monkeypatch,first_action):
    f=review; nid=create(f,[note_upload(f)]); ready,release,attempted=Event(),Event(),Event(); first_session=None
    locked=NoteRepository.locked_note
    file_lock = LocalStorageService.locked
    @contextmanager
    def waiting(self):
        if first_session is not None:
            attempted.set()
        with file_lock(self):
            yield

    def observed(self,*args):
        nonlocal first_session
        if first_session is not None and self.session is not first_session:
            assert release.is_set(), 'business lock attempted before storage lock released'
        record=locked(self,*args)
        if first_session is None:
            first_session=self.session; ready.set(); assert release.wait(10)
        return record
    approve=lambda:request(f,'POST',f'notes/{nid}/approve',json={},status=200 if first_action=='review' else 409)
    delete=lambda:mutate(f,'DELETE',nid)
    with ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as p:
        p.setattr(NoteRepository,'locked_note',observed)
        p.setattr(LocalStorageService, 'locked', waiting)
        first=pool.submit(approve if first_action=='review' else delete); assert ready.wait(5)
        second=pool.submit(delete if first_action=='review' else approve)
        try: assert attempted.wait(5) and not second.done()
        finally: release.set()
        first.result(timeout=15); second.result(timeout=15)
    result=request(f,'GET',f'notes/{nid}')['data']
    assert result['deleted_at'] is not None and result['images']==[]
    assert result['reviewer_id']==(f.admin_id if first_action=='review' else None)
    assert counts(f,nid)==dict(community_note=1,community_note_image=0,note_like=0,note_favorite=0)


@pytest.mark.parametrize('action',['like','favorite'])
@pytest.mark.parametrize('first_action',['interaction','offline'])
def test_note_offline_and_interaction_serialize_without_orphans(review,monkeypatch,action,first_action):
    f=review; nid=create(f); state(f,nid)
    ready,release,attempted=Event(),Event(),Event(); first_session=None; locked=NoteRepository.locked_note
    def observed(self,*args):
        nonlocal first_session
        if first_session is not None and self.session is not first_session: attempted.set()
        row=locked(self,*args)
        if first_session is None:
            first_session=self.session; ready.set(); assert release.wait(10)
        return row
    interact=lambda:mutate(f,'POST',nid,action,token=f.other_token,status=200 if first_action=='interaction' else 404)
    offline=lambda:request(f,'POST',f'notes/{nid}/offline',json={})
    with ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as p:
        p.setattr(NoteRepository,'locked_note',observed)
        first=pool.submit(interact if first_action=='interaction' else offline); assert ready.wait(5)
        second=pool.submit(offline if first_action=='interaction' else interact)
        try: assert attempted.wait(5) and not second.done()
        finally: release.set()
        first.result(timeout=15); second.result(timeout=15)
    assert request(f,'GET',f'notes/{nid}')['data']['status']=='offline'
    assert counts(f,nid)['note_like' if action=='like' else 'note_favorite']==int(first_action=='interaction')


@pytest.mark.parametrize('actions',[('approve','reject'),('reject','approve'),('offline','offline')])
def test_concurrent_admin_note_transitions_use_same_note_lock(review,monkeypatch,actions):
    f=review; nid=create(f)
    if actions[0]=='offline': state(f,nid)
    ready,release,attempted=Event(),Event(),Event(); first_session=None; locked=NoteRepository.locked_note
    def observed(self,*args):
        nonlocal first_session
        if first_session is not None and self.session is not first_session: attempted.set()
        row=locked(self,*args)
        if first_session is None:
            first_session=self.session; ready.set(); assert release.wait(10)
        return row
    def act(action,token=None,status=200):
        return request(f,'POST',f'notes/{nid}/{action}',token=token,status=status,json={'review_comment':'r'} if action=='reject' else {})
    with second_admin(f) as (_,token), ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as p:
        p.setattr(NoteRepository,'locked_note',observed)
        first=pool.submit(lambda:act(actions[0])); assert ready.wait(5)
        second=pool.submit(lambda:act(actions[1],token,409))
        try: assert attempted.wait(5) and not second.done()
        finally: release.set()
        first.result(timeout=15); second.result(timeout=15)
    assert request(f,'GET',f'notes/{nid}')['data']['status']=={'approve':'approved','reject':'rejected','offline':'offline'}[actions[0]]


@pytest.mark.parametrize('field',['restaurant_id','category_id'])
def test_dish_approval_current_reference_ignores_auth_snapshot(review,monkeypatch,field):
    f=review; sid,_=new_submission(f,'dish'); original=AdminReviewRepository.require_active_reference; changed=False
    def stale(self,key,value):
        nonlocal changed
        if key==field and not changed:
            changed=True; m=f.m['restaurant' if field=='restaurant_id' else 'category']
            with f.engine.begin() as c: c.execute(update(m).where(getattr(m,field)==value).values(status='offline'))
        return original(self,key,value)
    with monkeypatch.context() as p:
        p.setattr(AdminReviewRepository,'require_active_reference',stale)
        result=decide(f,'dish',sid,status=400)
    assert result['error']['details']['field']==field
    assert request(f,'GET',endpoint('dish',sid))['data']['status']=='pending'


@pytest.mark.parametrize('field',['restaurant_id','category_id'])
def test_dish_reference_locks_hold_until_approval_commit(review,monkeypatch,field):
    f=review; sid,_=new_submission(f,'dish'); ready,release,attempted=Event(),Event(),Event()
    original=AdminReviewRepository.require_active_reference
    def held(self,key,value):
        original(self,key,value)
        if key==field: ready.set(); assert release.wait(10)
    def offline():
        model=f.m['restaurant' if field=='restaurant_id' else 'category']; rid=f.rs[0] if field=='restaurant_id' else f.cats[0]
        with Session(f.engine) as s:
            attempted.set()
            row=s.scalar(select(model).where(getattr(model,field)==rid).with_for_update())
            row.status='offline'; s.commit()
    with ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as p:
        p.setattr(AdminReviewRepository,'require_active_reference',held)
        first=pool.submit(lambda:decide(f,'dish',sid)); assert ready.wait(5)
        second=pool.submit(offline)
        try: assert attempted.wait(5) and not second.done()
        finally: release.set()
        result=first.result(timeout=15); second.result(timeout=15)
    assert result['data']['submission']['status']=='approved'
    # Restaurant offlining hides its dishes; category status follows existing catalog rules.
    if field=='restaurant_id':
        assert f.client.get('/api/dishes/'+str(result['data']['dish']['dish_id'])).status_code==404


@pytest.mark.parametrize('kind',['restaurant','dish'])
@pytest.mark.parametrize('operation',['logout','revoke','disable'])
def test_approval_identity_lock_serializes_session_invalidation(review,monkeypatch,kind,operation):
    f=review; sid,_=new_submission(f,kind); ready,release,attempted=Event(),Event(),Event()
    original=AdminReviewRepository.submission; lock_identity=AdminAuthRepository.lock_identity; first_session=None
    def held(self,*args,**kwargs):
        nonlocal first_session
        row=original(self,*args,**kwargs)
        if kwargs.get('lock') and first_session is None:
            first_session=self.session; ready.set(); assert release.wait(10)
        return row
    def observed(self,*args):
        if first_session is not None and self.session is not first_session: attempted.set()
        return lock_identity(self,*args)
    def invalidate():
        if operation=='logout': return request(f,'POST','auth/logout')
        with Session(f.engine) as s:
            service=AdminAuthService(s)
            if operation=='revoke': service.revoke_all_admin_sessions(f.admin_id)
            else:
                credential,user=service.repo.lock_identity(f.admin_id)
                credential.status='disabled'
                service.repo.revoke_all_admin_sessions(f.admin_id,service.repo.now()); s.commit()
    with ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as p:
        p.setattr(AdminReviewRepository,'submission',held); p.setattr(AdminAuthRepository,'lock_identity',observed)
        first=pool.submit(lambda:decide(f,kind,sid)); assert ready.wait(5)
        second=pool.submit(invalidate)
        try: assert attempted.wait(5) and not second.done()
        finally: release.set()
        result=first.result(timeout=15); second.result(timeout=15)
    assert result['data']['submission']['status']=='approved'
    request(f,'GET',endpoint(kind,sid),status=401)


@pytest.mark.parametrize('other_operation',['cleanup','admin_patch'])
def test_approval_file_lock_excludes_cleanup_and_other_admin_patch(review,monkeypatch,other_operation):
    f=review; sid,path=new_submission(f,'restaurant',True); admin_image=upload(f,'restaurant',token=f.admin_token)
    ready,release,attempted=Event(),Event(),Event(); original=AdminReviewRepository.submission; locked=LocalStorageService.locked
    def held(self,*args,**kwargs):
        row=original(self,*args,**kwargs)
        if kwargs.get('lock'): ready.set(); assert release.wait(10)
        return row
    @contextmanager
    def tracked(self):
        if ready.is_set(): attempted.set()
        with locked(self): yield
    with second_admin(f) as (_,token), ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as p:
        # Upload belongs to the first administrator; PATCH uses that identity and would
        # block at auth before file lock. Use second administrator's real upload instead.
        if other_operation=='admin_patch': admin_image=upload(f,'restaurant',token=token)
        p.setattr(AdminReviewRepository,'submission',held); p.setattr(LocalStorageService,'locked',tracked)
        first=pool.submit(lambda:decide(f,'restaurant',sid)); assert ready.wait(5)
        def other():
            if other_operation=='cleanup':
                with Session(f.engine) as s: return stored(f).cleanup(s,apply=True)
            return request(f,'PATCH',f'restaurants/{f.rs[0]}',token=token,json={'cover_image_path':admin_image})
        second=pool.submit(other)
        try: assert attempted.wait(5) and not second.done()
        finally: release.set()
        first.result(timeout=15); second.result(timeout=15)
    assert stored(f).paths(path)[0].exists()


def test_note_write_hydration_uses_current_author_and_images_despite_auth_snapshot(review,monkeypatch):
    f=review; nid=create(f); image=note_upload(f); original=AdminAuthRepository.session_owner; changed=False
    def late(self,*args):
        nonlocal changed
        result=original(self,*args)
        if not changed:
            changed=True
            with f.engine.begin() as c:
                c.execute(update(f.m['app_user']).where(f.m['app_user'].user_id==f.uid).values(nickname='new current author'))
                c.execute(f.m['community_note_image'].__table__.insert().values(note_id=nid,image_path=image,sort_order=1))
        return result
    with monkeypatch.context() as p:
        p.setattr(AdminAuthRepository,'session_owner',late)
        result=request(f,'POST',f'notes/{nid}/approve',json={})['data']
    assert result['author']['nickname']=='new current author'
    assert result['images'][0]['image_path']==image


@pytest.mark.parametrize('kind',['restaurant','dish','note'])
def test_review_get_page_rr_snapshot_and_no_n_plus_one(review,monkeypatch,kind):
    f=review
    def add(): return create(f,[note_upload(f)]) if kind=='note' else new_submission(f,kind)[0]
    add(); original=AdminReviewRepository.page; scalar=Session.scalar; once=False
    model=f.m['community_note' if kind=='note' else kind+'_submission']
    def snapshot(self,statement,*args,**kwargs):
        nonlocal once
        result=scalar(self,statement,*args,**kwargs)
        if not once and 'count(*)' in str(statement).lower() and model.__table__.name in str(statement):
            once=True; add()
        return result
    with monkeypatch.context() as p:
        p.setattr(Session,'scalar',snapshot)
        result=request(f,'GET','notes' if kind=='note' else 'submissions',params={} if kind=='note' else {'type':kind})
    assert once and result['meta']['total']==len(result['data']['items'])==1
    for _ in range(3): add()
    sizes=[]
    for page_size in (1,20):
        before=len(f.sql)
        result=request(f,'GET','notes' if kind=='note' else 'submissions',params={'page_size':page_size}|({} if kind=='note' else {'type':kind}))
        # last_used_at may or may not need an UPDATE within the same UTC second.
        # Measure SELECTs, the actual N+1 concern, independently of that auth write.
        selected=[q for q in f.sql[before:] if q.lstrip().upper().startswith('SELECT')]
        sizes.append(len(selected))
        assert result['meta']['total']==5
    assert sizes[0]==sizes[1] and sizes[1]<=12
    queries=' '.join(selected)
    assert 'note_like' not in queries and 'note_favorite' not in queries
    author_queries=[q for q in selected if 'app_user.nickname' in q and 'JOIN app_user' not in q]
    assert len(author_queries)==1 and 'openid' not in author_queries[0]
    assert 'openid' not in str(result) and 'password_hash' not in str(result)


@pytest.mark.parametrize('action',['like','favorite'])
@pytest.mark.parametrize('first_action',['approve','interaction'])
def test_pending_note_approval_and_interaction_recheck_state_after_wait(review,monkeypatch,action,first_action):
    f=review; nid=create(f); ready,release,attempted=Event(),Event(),Event(); first_session=None
    locked=NoteRepository.locked_note
    def observed(self,*args):
        nonlocal first_session
        if first_session is not None and self.session is not first_session: attempted.set()
        row=locked(self,*args)
        if first_session is None:
            first_session=self.session; ready.set(); assert release.wait(10)
        return row
    approve=lambda:request(f,'POST',f'notes/{nid}/approve',json={})
    interact=lambda:mutate(f,'POST',nid,action,token=f.other_token,status=200 if first_action=='approve' else 404)
    with ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as p:
        p.setattr(NoteRepository,'locked_note',observed)
        first=pool.submit(approve if first_action=='approve' else interact); assert ready.wait(5)
        second=pool.submit(interact if first_action=='approve' else approve)
        try: assert attempted.wait(5) and not second.done()
        finally: release.set()
        first.result(timeout=15); second.result(timeout=15)
    assert request(f,'GET',f'notes/{nid}')['data']['status']=='approved'
    assert counts(f,nid)['note_like' if action=='like' else 'note_favorite']==int(first_action=='approve')
