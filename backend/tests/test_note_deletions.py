from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
import json

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.cli import cleanup_uploads
from app.repositories.note_repository import NoteRepository
from app.services.note_service import NoteService
from app.services.note_image_deletions import NoteImageDeletions
from app.services.storage_service import LocalStorageService
from test_admin_auth_api import admin_db, bearer, error, pytestmark
from test_admin_management_api import management
from test_submissions_api import submissions
from test_upload_api import empty_queue
from test_notes_api import notes, create, upload, state, mutate, get, counts, storage


def prepared(f,n=2,status='approved'):
    paths=[upload(f) for _ in range(n)]; nid=create(f,paths); state(f,nid,status)
    if status=='approved':
        mutate(f,'POST',nid,'like'); mutate(f,'POST',nid,'favorite',token=f.other_token)
    return nid,paths


def snapshot(f):
    return {str(path):path.read_bytes() for root in (f.settings.upload_root,f.settings.upload_metadata_root)
            for path in root.rglob('*') if path.is_file()}


def cli(f,monkeypatch,capsys,apply=False):
    monkeypatch.setattr(cleanup_uploads,'get_settings',lambda:f.settings)
    monkeypatch.setattr(cleanup_uploads,'get_session_factory',lambda:lambda:Session(f.engine))
    code=cleanup_uploads.main(['--apply'] if apply else [])
    return code,json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('status',['pending','approved','rejected','offline'])
def test_delete_own_any_status_retains_body_review_and_clears_children(notes,status):
    f=notes; nid,paths=prepared(f,status=status); service=storage(f)
    with Session(f.engine) as session:
        row=session.get(f.m['community_note'],nid)
        fields=('title','content','status','user_id','reviewer_id','review_comment','reviewed_at','created_at')
        before={key:getattr(row,key) for key in fields}
    assert mutate(f,'DELETE',nid)['data']==dict(note_id=nid,deleted=True)
    assert mutate(f,'DELETE',nid)['data']==dict(note_id=nid,deleted=True)
    assert counts(f,nid)==dict(community_note=1,community_note_image=0,note_like=0,note_favorite=0)
    with Session(f.engine) as session:
        row=session.get(f.m['community_note'],nid)
        assert before=={key:getattr(row,key) for key in fields} and row.deleted_at is not None
    assert all(not service.paths(p)[0].exists() and not service.paths(p)[1].exists() for p in paths)
    assert service.deletions.tasks()==[]
    assert get(f,'/api/me/notes',token=f.token)['meta']['total']==0
    assert get(f,f'/api/notes/{nid}',status=404)['error']['code']=='NOT_FOUND'


def test_delete_other_and_missing_are_hidden(notes):
    f=notes; nid,paths=prepared(f)
    before=snapshot(f)
    assert mutate(f,'DELETE',nid,token=f.other_token,status=404)['error']['code']=='NOT_FOUND'
    assert mutate(f,'DELETE',18446744073709551615,status=404)['error']['code']=='NOT_FOUND'
    assert snapshot(f)==before and counts(f,nid)['community_note_image']==2


@pytest.mark.parametrize('stage',['task','flush','commit'])
def test_precommit_delete_failure_keeps_valid_files_and_cancels_residual_job(notes,monkeypatch,capsys,stage):
    f=notes; nid,paths=prepared(f); service=storage(f); before=snapshot(f)
    soft=NoteRepository.soft_delete
    def fail(*args,**kwargs): raise OSError('synthetic precommit deletion failure')
    def flushed(self,note): soft(self,note); fail()
    with monkeypatch.context() as patch:
        if stage=='task': patch.setattr(NoteImageDeletions,'create',fail)
        elif stage=='flush': patch.setattr(NoteRepository,'soft_delete',flushed)
        else: patch.setattr(Session,'commit',fail)
        mutate(f,'DELETE',nid,status=500)
    assert counts(f,nid)==dict(community_note=1,community_note_image=2,note_like=1,note_favorite=1)
    with Session(f.engine) as session: assert session.get(f.m['community_note'],nid).deleted_at is None
    for path,data in before.items(): assert Path(path).read_bytes()==data
    if stage!='task':
        assert len(service.deletions.tasks())==1
        unchanged=snapshot(f)
        assert cli(f,monkeypatch,capsys)[0]==0 and snapshot(f)==unchanged
        code,result=cli(f,monkeypatch,capsys,True)
        assert code==0 and result['deletion_cancelled']==1 and result['deletion_paths']==0
        assert service.deletions.tasks()==[]
    else: assert service.deletions.tasks()==[]
    assert all(service.paths(p)[0].exists() for p in paths)


def test_postcommit_crash_job_survives_dry_run_and_apply_retry(notes,monkeypatch,capsys):
    f=notes; nid,paths=prepared(f); service=storage(f)
    def stop(*args): raise RuntimeError('synthetic abrupt stop after DB commit')
    with monkeypatch.context() as patch:
        patch.setattr(NoteService,'finish_deletion',stop)
        mutate(f,'DELETE',nid,status=500)
    assert counts(f,nid)==dict(community_note=1,community_note_image=0,note_like=0,note_favorite=0)
    assert len(service.deletions.tasks())==1 and all(service.paths(p)[0].exists() for p in paths)
    before=snapshot(f)
    code,dry=cli(f,monkeypatch,capsys)
    assert code==0 and dry['deletion_candidates']==2 and dry['deletion_paths']==0 and snapshot(f)==before
    code,applied=cli(f,monkeypatch,capsys,True)
    assert code==0 and applied['deletion_completed']==1 and applied['deletion_paths']==2
    assert service.deletions.tasks()==[] and all(not service.paths(p)[0].exists() for p in paths)
    assert cli(f,monkeypatch,capsys,True)==(0,dict(apply=True,candidates=0,deleted=0,repaired=0,errors=0,**empty_queue()))


@pytest.mark.parametrize('failure',['image','manifest'])
def test_disk_failure_partial_success_and_retry_are_idempotent(notes,monkeypatch,capsys,failure):
    f=notes; nid,paths=prepared(f); service=storage(f)
    denied=service.paths(paths[0])[0 if failure=='image' else 1]; unlink=Path.unlink
    def fail(self,*args,**kwargs):
        if self==denied: raise PermissionError('synthetic disk failure')
        return unlink(self,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path,'unlink',fail)
        assert mutate(f,'DELETE',nid)['data']['deleted']
        assert len(service.deletions.tasks())==1
        assert not service.paths(paths[1])[0].exists()
        assert cli(f,monkeypatch,capsys,True)[0]==1
    code,result=cli(f,monkeypatch,capsys,True)
    assert code==0 and result['deletion_completed']==1
    assert not denied.exists() and service.deletions.tasks()==[]


@pytest.mark.parametrize('corruption',['json','owner','note','path','version'])
def test_corrupt_or_unauthorized_task_fails_closed(notes,monkeypatch,capsys,corruption):
    f=notes; nid,paths=prepared(f); service=storage(f)
    images = [dict(image_path=p, image_id=service.read_manifest(p)[2]['binding']['resource_id']) for p in paths]
    with service.locked(): task=service.deletions.create(nid,f.uid,images)
    with f.engine.begin() as conn:
        conn.execute(update(f.m['community_note']).where(f.m['community_note'].note_id==nid).values(deleted_at='2026-12-12 03:00:00'))
        conn.execute(f.m['community_note_image'].__table__.delete().where(f.m['community_note_image'].note_id==nid))
    value=json.loads(task.read_text())
    if corruption=='json': task.write_text('broken',encoding='utf-8')
    else:
        if corruption=='owner': value['owner_id']=f.other_id
        if corruption=='note': value['note_id']=18446744073709551615
        if corruption=='path': value['images'][0]['image_path']='uploads/note_image/../../outside.txt'
        if corruption=='version': value['version']=3
        task.write_text(json.dumps(value),encoding='utf-8')
    outside=f.settings.upload_root.parent/'outside.txt'; outside.write_text('keep',encoding='utf-8')
    before=snapshot(f)
    for apply in (False,True):
        code,result=cli(f,monkeypatch,capsys,apply)
        assert code==1 and result['errors']>=1 and snapshot(f)==before
    assert task.exists() and outside.read_text()=='keep' and all(service.paths(p)[0].exists() for p in paths)


def test_still_referenced_path_is_retained_and_other_paths_cleaned(notes,monkeypatch,capsys):
    f=notes; nid,paths=prepared(f); service=storage(f)
    with f.engine.begin() as conn:
        conn.execute(update(f.m['restaurant']).where(f.m['restaurant'].restaurant_id==f.rs[0]).values(cover_image_path=paths[0]))
    mutate(f,'DELETE',nid)
    assert service.paths(paths[0])[0].exists() and not service.paths(paths[1])[0].exists()
    assert len(service.deletions.tasks())==1
    code,result=cli(f,monkeypatch,capsys,True)
    assert code==1 and result['errors']>=1
    with f.engine.begin() as conn:
        conn.execute(update(f.m['restaurant']).where(f.m['restaurant'].restaurant_id==f.rs[0]).values(cover_image_path=None))
    assert cli(f,monkeypatch,capsys,True)[0]==0 and not service.paths(paths[0])[0].exists()


@pytest.mark.parametrize('phase',['note','references'])
def test_deletion_database_query_failure_retains_files_and_job(notes,monkeypatch,capsys,phase):
    f=notes; nid,paths=prepared(f); service=storage(f)
    execute,scalar=Session.execute,Session.scalar
    def failed_execute(self,statement,*args,**kwargs):
        if str(statement).startswith('SELECT user_id,deleted_at FROM community_note'):
            return execute(self,text('SELECT be07_missing_column FROM community_note'))
        return execute(self,statement,*args,**kwargs)
    def failed_scalar(self,statement,*args,**kwargs):
        if str(statement).startswith('SELECT 1 FROM restaurant WHERE cover_image_path=:path'):
            return scalar(self,text('SELECT be07_missing_column FROM restaurant'))
        return scalar(self,statement,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Session,'execute' if phase=='note' else 'scalar',failed_execute if phase=='note' else failed_scalar)
        assert mutate(f,'DELETE',nid)['data']['deleted']
        assert len(service.deletions.tasks())==1 and all(service.paths(p)[0].exists() for p in paths)
        code,result=cli(f,monkeypatch,capsys,True)
        assert code==1 and result['errors']>=1
    assert cli(f,monkeypatch,capsys,True)[0]==0 and service.deletions.tasks()==[]


def test_invalid_historical_path_never_accesses_outside_root(notes):
    f=notes; nid=create(f); outside=f.settings.upload_root.parent/'keep.txt'; outside.write_text('keep')
    with f.engine.begin() as conn:
        conn.execute(f.m['community_note_image'].__table__.insert().values(note_id=nid,image_path=str(outside),sort_order=1))
    assert mutate(f,'DELETE',nid,status=400)['error']['code']=='VALIDATION_ERROR'
    assert outside.read_text()=='keep' and counts(f,nid)['community_note_image']==1
    with Session(f.engine) as session: assert session.get(f.m['community_note'],nid).deleted_at is None


@pytest.mark.parametrize('action',['like','favorite'])
def test_interaction_then_delete_serializes_and_leaves_no_orphans(notes,monkeypatch,action):
    f=notes; nid=create(f); state(f,nid)
    ready,release,attempted=Event(),Event(),Event(); first_session=None
    interact,locked=NoteRepository.interact,NoteRepository.locked_note
    def held_interaction(self,*args):
        nonlocal first_session
        first_session=self.session
        result=interact(self,*args); ready.set(); assert release.wait(10); return result
    def tracked_lock(self,*args):
        if first_session is not None and self.session is not first_session: attempted.set()
        return locked(self,*args)
    with ThreadPoolExecutor(max_workers=2) as pool:
        with monkeypatch.context() as patch:
            patch.setattr(NoteRepository,'interact',held_interaction)
            patch.setattr(NoteRepository,'locked_note',tracked_lock)
            first=pool.submit(lambda:mutate(f,'POST',nid,action))
            assert ready.wait(5)
            second=pool.submit(lambda:mutate(f,'DELETE',nid))
            try: assert attempted.wait(5) and not second.done()
            finally: release.set()
            first.result(timeout=15); second.result(timeout=15)
    assert counts(f,nid)==dict(community_note=1,community_note_image=0,note_like=0,note_favorite=0)
    assert mutate(f,'POST',nid,action,status=404)['error']['code']=='NOT_FOUND'


@pytest.mark.parametrize('action',['like','favorite'])
def test_delete_then_interaction_rechecks_after_note_lock(notes,monkeypatch,action):
    f=notes; nid=create(f); state(f,nid); attempted=Event(); future=None; deleting_session=None
    soft,locked=NoteRepository.soft_delete,NoteRepository.locked_note
    def tracked(self,*args):
        if deleting_session is not None and self.session is not deleting_session: attempted.set()
        return locked(self,*args)
    with ThreadPoolExecutor(max_workers=1) as pool:
        def held(self,note):
            nonlocal future,deleting_session
            deleting_session=self.session; soft(self,note)
            future=pool.submit(lambda:mutate(f,'POST',nid,action,status=404))
            assert attempted.wait(5) and not future.done()
        with monkeypatch.context() as patch:
            patch.setattr(NoteRepository,'locked_note',tracked)
            patch.setattr(NoteRepository,'soft_delete',held)
            mutate(f,'DELETE',nid)
            future.result(timeout=15)
    assert counts(f,nid)==dict(community_note=1,community_note_image=0,note_like=0,note_favorite=0)


def test_temporary_image_delete_job_blocks_concurrent_rebind_before_cleanup(notes,monkeypatch,capsys):
    f=notes; path=upload(f); service=storage(f); write=LocalStorageService.write_manifest
    def fail_archive(self,destination,value):
        if value['status']=='attached': raise OSError('synthetic archive failure')
        return write(self,destination,value)
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'write_manifest',fail_archive)
        error(f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='t',content='c',image_paths=[path])),500,'INTERNAL_ERROR')
    nid=get(f,'/api/me/notes',token=f.token)['data']['items'][0]['note_id']
    assert service.read_manifest(path)[2]['status']=='temporary'
    attempted=Event(); future=None; batch=LocalStorageService.batch_reference_lease
    @contextmanager
    def tracked(self,*args,**kwargs):
        attempted.set()
        with batch(self,*args,**kwargs) as image_ids: yield image_ids
    with ThreadPoolExecutor(max_workers=1) as pool:
        def stopped(self,storage_instance,task):
            nonlocal future
            future=pool.submit(lambda:f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='new',content='new',image_paths=[path])))
            assert attempted.wait(5) and not future.done()
            # Simulate a process ending before it processes the durable deletion job.
        with monkeypatch.context() as patch:
            patch.setattr(NoteService,'finish_deletion',stopped)
            patch.setattr(LocalStorageService,'batch_reference_lease',tracked)
            mutate(f,'DELETE',nid)
            error(future.result(timeout=15),409,'CONFLICT')
    assert counts(f)['community_note']==1 and counts(f,nid)['community_note_image']==0
    assert len(service.deletions.tasks())==1 and service.paths(path)[0].exists()
    assert cli(f,monkeypatch,capsys,True)[0]==0 and not service.paths(path)[0].exists()


def test_job_removal_failure_retries_already_absent_images(notes,monkeypatch,capsys):
    f=notes; nid,paths=prepared(f); service=storage(f); unlink=Path.unlink
    def failed(self,*args,**kwargs):
        if self.parent==service.deletions.root and self.suffix=='.json': raise PermissionError('synthetic job unlink failure')
        return unlink(self,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path,'unlink',failed)
        mutate(f,'DELETE',nid)
        assert len(service.deletions.tasks())==1 and all(not service.paths(p)[0].exists() for p in paths)
        assert cli(f,monkeypatch,capsys,True)[0]==1
    assert cli(f,monkeypatch,capsys,True)[0]==0 and service.deletions.tasks()==[]


def test_unreadable_jobs_fail_closed_for_binding_and_cleanup(notes,monkeypatch,capsys):
    f=notes; nid=create(f); path=upload(f); service=storage(f)
    with service.locked(): service.deletions.create(nid,f.uid,[dict(image_path=path,image_id=1)])
    _,meta,value=service.read_manifest(path); value['uploaded_at']='2020-01-01T00:00:00Z'; service.write_manifest(meta,value)
    original=Path.iterdir
    def denied(self):
        if self==service.deletions.root: raise PermissionError('synthetic private job read failure')
        return original(self)
    with monkeypatch.context() as patch:
        patch.setattr(Path,'iterdir',denied)
        error(f.client.post('/api/notes',headers=bearer(f.token),json=dict(title='new',content='c',image_paths=[path])),409,'CONFLICT')
        code,result=cli(f,monkeypatch,capsys,True)
        assert code==1 and result['errors']>=1
    assert service.paths(path)[0].exists() and service.read_manifest(path)[2]['status']=='temporary'


def deferred_delete(f,monkeypatch,n=1):
    nid,paths=prepared(f,n=n); service=storage(f)
    with monkeypatch.context() as patch:
        patch.setattr(NoteService,'finish_deletion',lambda *args:None)
        mutate(f,'DELETE',nid)
    task,=service.deletions.tasks()
    return service,task,paths


@pytest.mark.parametrize('status',['temporary','attached'])
def test_deletion_checks_valid_ownership_in_both_manifest_states(notes,monkeypatch,capsys,status):
    nid,paths=prepared(notes,n=1); service=storage(notes)
    target,meta,value=service.read_manifest(paths[0])
    original_binding = value.pop('binding')
    value.pop('manifest_version')
    value['status']=status
    service.write_manifest(meta,value)
    with monkeypatch.context() as patch:
        patch.setattr(NoteService,'finish_deletion',lambda *args:None)
        mutate(notes,'DELETE',nid)
    task,=service.deletions.tasks()
    assert service.read_manifest(paths[0])[2]['binding']==original_binding
    code,result=cli(notes,monkeypatch,capsys,True)
    assert code==0 and result['deletion_completed']==1
    assert not target.exists() and not meta.exists() and not task.exists()


@pytest.mark.parametrize('field,value',[
    ('owner_id','other'),('owner_type','admin'),('purpose','dish_image'),
    ('image_path','uploads/note_image/2026/12/'+'f'*32+'.png'),('status','invalid'),
    ('owner_id',True),('mime_type','image/jpeg')])
def test_deletion_manifest_invalid_binding_fails_closed(notes,monkeypatch,capsys,field,value):
    f=notes; service,task,paths=deferred_delete(f,monkeypatch)
    _,meta,manifest=service.read_manifest(paths[0])
    manifest[field]=f.other_id if value=='other' else value
    service.write_manifest(meta,manifest); before=snapshot(f)
    for apply in (False,True):
        code,result=cli(f,monkeypatch,capsys,apply)
        assert code==1 and result['errors']>=1 and snapshot(f)==before
    assert task.exists()


@pytest.mark.parametrize('contents',['broken','{}','[]'])
def test_deletion_corrupt_manifest_preserves_image_and_task(notes,monkeypatch,capsys,contents):
    service,task,paths=deferred_delete(notes,monkeypatch)
    target,meta=service.paths(paths[0]); meta.write_text(contents,encoding='utf-8')
    before=snapshot(notes)
    assert cli(notes,monkeypatch,capsys,True)[0]==1
    assert snapshot(notes)==before and target.exists() and task.exists()


@pytest.mark.parametrize('absent',['manifest','image','both'])
def test_deletion_missing_file_boundaries(notes,monkeypatch,capsys,absent):
    service,task,paths=deferred_delete(notes,monkeypatch)
    target,meta=service.paths(paths[0]); original=meta.read_bytes()
    if absent in ('manifest','both'): meta.unlink()
    if absent in ('image','both'): target.unlink()
    before=snapshot(notes)
    code,result=cli(notes,monkeypatch,capsys,True)
    if absent=='manifest':
        assert code==1 and result['errors']>=1 and snapshot(notes)==before and task.exists()
        meta.write_bytes(original)
        assert cli(notes,monkeypatch,capsys,True)[0]==0
    else:
        assert code==0 and result['deletion_completed']==1
    assert not target.exists() and not meta.exists() and not task.exists()


def test_cleanup_foreign_real_upload_is_preserved_with_partial_retry(notes,monkeypatch,capsys):
    f=notes; service,task,paths=deferred_delete(f,monkeypatch)
    foreign=upload(f,token=f.other_token)
    target,meta,manifest=service.read_manifest(foreign)
    assert manifest['owner_id']==f.other_id and manifest['status']=='temporary'
    original=(target.read_bytes(),meta.read_bytes())
    value=service.deletions.read(task); value['images'].append(dict(image_path=foreign,image_id=18446744073709551615))
    task.write_text(json.dumps(value),encoding='utf-8')
    before=snapshot(f)
    code,result=cli(f,monkeypatch,capsys)
    assert code==1 and result['errors']>=1 and snapshot(f)==before
    code,result=cli(f,monkeypatch,capsys,True)
    assert code==1 and result['deletion_paths']==1 and result['errors']>=1
    assert not service.paths(paths[0])[0].exists() and task.exists()
    assert (target.read_bytes(),meta.read_bytes())==original
    # Repair only the forged job; the foreign manifest remains unchanged.
    value['images'].pop(); task.write_text(json.dumps(value),encoding='utf-8')
    assert cli(f,monkeypatch,capsys,True)[0]==0 and not task.exists()
    assert (target.read_bytes(),meta.read_bytes())==original


def test_partial_manifest_failure_then_repair_is_retryable(notes,monkeypatch,capsys):
    f=notes; service,task,paths=deferred_delete(f,monkeypatch,n=2)
    target,meta,value=service.read_manifest(paths[1]); original=meta.read_bytes()
    value['owner_id']=f.other_id; service.write_manifest(meta,value)
    code,result=cli(f,monkeypatch,capsys,True)
    assert code==1 and result['deletion_paths']==1 and task.exists()
    assert all(not p.exists() for p in service.paths(paths[0])) and target.exists() and meta.exists()
    meta.write_bytes(original)
    assert cli(f,monkeypatch,capsys,True)[0]==0
    assert not task.exists() and not target.exists() and not meta.exists()


def test_deletion_job_post_replace_sync_error_preserves_live_note(notes,monkeypatch,capsys):
    from app.services.storage_service import DirectorySyncError
    f=notes; nid,paths=prepared(f); service=storage(f); before=snapshot(f)
    original=LocalStorageService.atomic_write
    def fail_after_replace(self,destination,data,staging):
        original(self,destination,data,staging)
        if destination.parent.name=='deletions': raise DirectorySyncError(destination)
    with monkeypatch.context() as patch:
        patch.setattr(LocalStorageService,'atomic_write',fail_after_replace)
        mutate(f,'DELETE',nid,status=500)
    assert counts(f,nid)==dict(community_note=1,community_note_image=2,note_like=1,note_favorite=1)
    with Session(f.engine) as session: assert session.get(f.m['community_note'],nid).deleted_at is None
    assert len(service.deletions.tasks())==1
    for path,data in before.items(): assert Path(path).read_bytes()==data
    code,result=cli(f,monkeypatch,capsys,True)
    assert code==0 and result['deletion_cancelled']==1 and result['deletion_paths']==0
    assert all(service.paths(p)[0].exists() for p in paths) and service.deletions.tasks()==[]
