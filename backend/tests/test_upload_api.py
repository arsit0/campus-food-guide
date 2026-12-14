from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import jwt
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.cli import cleanup_uploads
from app.core.admin_security import token_digest
from app.core.config import get_settings
from app.core.security import issue_token
from app.main import app
from app.services.storage_service import LocalStorageService, PATH
from test_admin_auth_api import admin_db, bearer, error, login, pytestmark
from test_auth_unit import KEY
from test_upload_unit import changed, image_bytes, stored


@pytest.fixture
def uploads(admin_db,tmp_path,monkeypatch):
    settings=changed(admin_db[6],upload_root=tmp_path/'images',upload_metadata_root=tmp_path/'private',
                     upload_public_base_url='https://images.example.test')
    settings.upload_root.mkdir()
    app.dependency_overrides[get_settings]=lambda:settings
    static=next(route.app for route in app.routes if getattr(route,'path',None)=='/uploads')
    monkeypatch.setattr(static,'directory',str(settings.upload_root))
    monkeypatch.setattr(static,'all_directories',[str(settings.upload_root)])
    token=issue_token(admin_db[5],settings)[0]
    return admin_db,settings,token


def post(fixture,*,token=None,purpose='note_image',data=None,**kwargs):
    admin,_,user=fixture
    return admin[0].post('/api/uploads/images',headers=bearer(token or user),
        data={'purpose':purpose},files={'file':('../../fake.exe',image_bytes() if data is None else data,'application/x-forged')},**kwargs)


@pytest.mark.parametrize('owner,purpose,status',[
    ('user','restaurant_cover',200),('user','dish_image',200),('user','note_image',200),
    ('admin','restaurant_cover',200),('admin','dish_image',200),('admin','note_image',403)])
def test_permissions_files_manifest_static_url(uploads,owner,purpose,status,caplog):
    admin,settings,user=uploads
    token=login(admin)['data']['access_token'] if owner=='admin' else user
    response=post(uploads,token=token,purpose=purpose)
    if status!=200:
        error(response,status,'FORBIDDEN')
        assert not list(settings.upload_root.rglob('*.png'))
        return
    assert response.status_code==200,response.text
    data=response.json()['data']
    assert set(data)=={'image_path','url','mime_type','size_bytes'} and PATH.fullmatch(data['image_path'])
    assert data['url']=='https://images.example.test/'+data['image_path']
    service=LocalStorageService(settings)
    target,meta,manifest=service.read_manifest(data['image_path'])
    assert target.read_bytes()==image_bytes() and target.stat().st_size==data['size_bytes']
    assert manifest['owner_type']==owner and manifest['owner_id']==admin[3 if owner=='admin' else 5]
    assert manifest['purpose']==purpose and manifest['status']=='temporary'
    assert not meta.is_relative_to(settings.upload_root)
    static=admin[0].get('/'+data['image_path'])
    assert static.status_code==200 and static.content==target.read_bytes()
    for path in ['/uploads/','/uploads/../private/'+meta.name,'/uploads/'+meta.name]:
        assert admin[0].get(path).status_code==404
    assert str(settings.upload_root) not in response.text and token not in caplog.text


def test_trusted_url_ignores_host_and_repeated_names(uploads):
    admin,_,token=uploads
    args=dict(data={'purpose':'dish_image'},files={'file':('same.jpg',image_bytes('WEBP'),'image/jpeg')},
              headers={**bearer(token),'Host':'attacker.example','Forwarded':'host=attacker.example'})
    results=[admin[0].post('/api/uploads/images',**args).json()['data'] for _ in range(2)]
    assert results[0]['image_path']!=results[1]['image_path']
    assert all(x['url'].startswith('https://images.example.test/uploads/') and x['mime_type']=='image/webp' and x['image_path'].endswith('.webp') for x in results)


@pytest.mark.parametrize('fmt',['JPEG','PNG','WEBP'])
def test_final_orientation_response_size(uploads,fmt):
    admin,settings,_=uploads
    response=post(uploads,data=image_bytes(fmt,orientation=6))
    assert response.status_code==200,response.text
    data=response.json()['data']
    service=LocalStorageService(settings)
    target,_,manifest=service.read_manifest(data['image_path'])
    assert data['size_bytes']==target.stat().st_size
    assert manifest['reencode_reasons']==['exif_orientation']


@pytest.mark.parametrize('variant',['missing_purpose','invalid_purpose','missing_file','two_files','two_purposes','extra_field','identity_field'])
def test_multipart_validation(uploads,variant):
    admin,_,token=uploads
    data=[('purpose','note_image')]
    files=[('file',('ok.png',image_bytes(),'image/png'))]
    if variant=='missing_purpose': data=[]
    if variant=='invalid_purpose': data=[('purpose','other')]
    if variant=='missing_file': files=[]
    if variant=='two_files': files*=2
    if variant=='two_purposes': data*=2
    if variant in ('extra_field','identity_field'): data.append(('user_id' if variant=='identity_field' else 'extra','123'))
    # Multipart fields represented as file tuples with filename=None retain duplicates.
    response=admin[0].post('/api/uploads/images',headers=bearer(token),files=files+[(k,(None,v)) for k,v in data])
    error(response,400,'VALIDATION_ERROR')


@pytest.mark.parametrize('data,status,code',[(b'fake',415,'UNSUPPORTED_MEDIA_TYPE'),(b'\x00\x00\x00\x18ftypheic',415,'UNSUPPORTED_MEDIA_TYPE')])
def test_rejected_decode_api(uploads,data,status,code):
    error(post(uploads,data=data),status,code)


def test_stream_and_pixel_limits_no_orphans(uploads):
    admin,settings,_=uploads
    for limit,payload in [({'upload_max_bytes':10},image_bytes()),({'upload_max_bytes':10},b'x'*70000),
                          ({'upload_max_pixels':1},image_bytes()),({'upload_max_edge':1},image_bytes())]:
        overridden=changed(settings,**limit)
        app.dependency_overrides[get_settings]=lambda:overridden
        error(post(uploads,data=payload),413,'FILE_TOO_LARGE')
    assert not list(settings.upload_root.rglob('*.png'))


def test_user_auth_failures(uploads):
    admin,settings,token=uploads
    client,engine,m,_,_,uid,*_=admin
    args=dict(data={'purpose':'note_image'},files={'file':('ok.png',image_bytes(),'image/png')})
    error(client.post('/api/uploads/images',**args),401,'AUTH_REQUIRED')
    error(post(uploads,token='forged'),401,'AUTH_INVALID')
    claims=jwt.decode(token,KEY,algorithms=['HS256'],options={'verify_signature':False})
    claims['iat']-=604801; claims['exp']-=604801
    expired=jwt.encode(claims,KEY,algorithm='HS256')
    error(post(uploads,token=expired),401,'AUTH_EXPIRED')
    for values,code in [({'status':'disabled'},'ACCOUNT_DISABLED'),({'status':'active','role':'admin'},'FORBIDDEN')]:
        with engine.begin() as conn:
            conn.execute(update(m['app_user']).where(m['app_user'].user_id==uid).values(**values))
        error(post(uploads),403,code)


def test_admin_invalid_expired_revoked_disabled(uploads):
    admin,settings,_=uploads
    client,engine,m,uid,*_=admin
    error(post(uploads,token='adm_'+'a'*43,purpose='dish_image'),401,'AUTH_INVALID')
    token=login(admin)['data']['access_token']
    with Session(engine) as session:
        row=session.get(m['admin_session'],token_digest(token))
        now=session.scalar(select(func.utc_timestamp()))
        row.created_at=now-timedelta(hours=9); row.expires_at=now-timedelta(hours=1)
        session.commit()
    error(post(uploads,token=token,purpose='dish_image'),401,'AUTH_EXPIRED')
    token=login(admin)['data']['access_token']
    client.post('/api/admin/auth/logout',headers=bearer(token))
    error(post(uploads,token=token,purpose='dish_image'),401,'AUTH_INVALID')
    token=login(admin)['data']['access_token']
    with engine.begin() as conn:
        conn.execute(update(m['app_user']).where(m['app_user'].user_id==uid).values(status='disabled'))
    error(post(uploads,token=token,purpose='dish_image'),403,'ACCOUNT_DISABLED')
    assert not list(settings.upload_root.rglob('*.png'))


def test_disk_failure_safe_error(uploads,monkeypatch,caplog):
    _,settings,token=uploads
    def fail(*args):
        raise OSError(str(settings.upload_root)+' synthetic disk failure')
    monkeypatch.setattr(LocalStorageService,'atomic_write',fail)
    response=post(uploads)
    error(response,500,'INTERNAL_ERROR')
    assert str(settings.upload_root) not in response.text and token not in caplog.text
    assert not list(settings.upload_root.rglob('*.png'))


def test_admin_commit_failure_removes_uploaded_file(uploads,monkeypatch):
    admin,settings,_=uploads
    token=login(admin)['data']['access_token']
    def fail(self):
        raise RuntimeError('synthetic commit failure')
    with monkeypatch.context() as patch:
        patch.setattr(Session,'commit',fail)
        error(post(uploads,token=token,purpose='dish_image'),500,'INTERNAL_ERROR')
    assert not list(settings.upload_root.rglob('*.png'))
    assert not list(settings.upload_metadata_root.glob('*.json'))


def empty_queue():
    return dict(directory_fsync_supported=os.name == 'posix',
                deletion_tasks=0, deletion_candidates=0, deletion_paths=0,
                deletion_completed=0, deletion_cancelled=0, deletion_errors=0, oldest_task_age_seconds=0)


def expire(service,path):
    _,meta,manifest=service.read_manifest(path)
    manifest['uploaded_at']=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
    service.write_manifest(meta,manifest)


def test_cleanup_dry_run_apply_retry_and_cli(uploads,monkeypatch,capsys):
    admin,settings,_=uploads
    service,old=stored(settings)
    _,recent=stored(settings)
    _,attached=stored(settings)
    service.mark_upload_attached(attached)
    expire(service,old); expire(service,attached)
    target,meta=service.paths(old)
    monkeypatch.setattr(cleanup_uploads,'get_settings',lambda:settings)
    monkeypatch.setattr(cleanup_uploads,'get_session_factory',lambda:lambda:Session(admin[1]))
    assert cleanup_uploads.main([])==0
    counts=json.loads(capsys.readouterr().out)
    assert counts==dict(apply=False,candidates=1,deleted=0,repaired=0,errors=0,**empty_queue())
    assert target.exists() and meta.exists()
    original=Path.unlink
    def denied(self,*args,**kwargs):
        if self==target: raise PermissionError('synthetic delete failure')
        return original(self,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path,'unlink',denied)
        assert cleanup_uploads.main(['--apply'])==1
        assert json.loads(capsys.readouterr().out)['errors']==1
    assert target.exists() and meta.exists()
    assert cleanup_uploads.main(['--apply'])==0
    assert json.loads(capsys.readouterr().out)['deleted']==1
    assert not target.exists() and not meta.exists()
    assert service.paths(recent)[0].exists() and service.paths(attached)[0].exists()


@pytest.mark.parametrize('table,column,purpose',[
    ('restaurant','cover_image_path','restaurant_cover'),('dish','image_path','dish_image'),
    ('restaurant_submission','cover_image_path','restaurant_cover'),('dish_submission','image_path','dish_image'),
    ('community_note_image','image_path','note_image')])
@pytest.mark.parametrize('damage',['intact','missing','sha256','size','limit'])
def test_mysql_references_prevent_delete_and_repair(uploads,table,column,purpose,damage,monkeypatch,capsys):
    admin,settings,_=uploads
    engine,uid=admin[1],admin[5]
    service,path=stored(settings,owner_id=uid,purpose=purpose)
    expire(service,path)
    created=[]
    try:
        with engine.begin() as conn:
            def insert(table,pk,**values):
                ident=conn.execute(text(f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join(':'+k for k in values)})"),values).lastrowid
                created.append((table,pk,ident))
                return ident
            rid=insert('restaurant','restaurant_id',name='upload synthetic',address='test',latitude=22,longitude=113,
                       cover_image_path=path if table=='restaurant' else None)
            cid=insert('category','category_id',category_name=Path(path).stem[:25])
            if table=='dish': insert(table,'dish_id',restaurant_id=rid,category_id=cid,dish_name='test',image_path=path)
            if table=='restaurant_submission': insert(table,'submission_id',user_id=uid,name='test',address='test',cover_image_path=path)
            if table=='dish_submission': insert(table,'submission_id',user_id=uid,restaurant_id=rid,category_id=cid,dish_name='test',image_path=path)
            if table=='community_note_image':
                nid=insert('community_note','note_id',user_id=uid,title='test',content='synthetic test')
                insert(table,'image_id',note_id=nid,image_path=path,sort_order=1)
        if damage!='intact':
            target,meta=service.paths(path)
            if damage=='missing':
                target.unlink()
            elif damage=='sha256':
                data=target.read_bytes()
                target.write_bytes(bytes([data[0]^1])+data[1:])
            elif damage=='size':
                target.write_bytes(target.read_bytes()+b'x')
            else:
                service=LocalStorageService(changed(settings,upload_max_bytes=target.stat().st_size-1))
            before=meta.read_bytes()
            contents=target.read_bytes() if target.exists() else None
            monkeypatch.setattr(cleanup_uploads,'get_settings',lambda:service.settings)
            monkeypatch.setattr(cleanup_uploads,'get_session_factory',lambda:lambda:Session(engine))
            for argv in ([],['--apply']):
                assert cleanup_uploads.main(argv)==1
                assert json.loads(capsys.readouterr().out)==dict(
                    apply=bool(argv),candidates=0,deleted=0,repaired=0,errors=1,**empty_queue())
                assert meta.read_bytes()==before
                assert (target.read_bytes() if target.exists() else None)==contents
                assert service.read_manifest(path)[2]['status']=='temporary'
                with Session(engine) as session:
                    assert session.scalar(text(f'SELECT COUNT(*) FROM {table} WHERE {column}=:path'),{'path':path})==1
            return
        with Session(engine) as session:
            assert service.cleanup(session)==dict(candidates=0,deleted=0,repaired=0,errors=0)
        assert service.read_manifest(path)[2]['status']=='temporary'
        with Session(engine) as session:
            assert service.cleanup(session,apply=True)==dict(candidates=0,deleted=0,repaired=1,errors=0)
        assert service.read_manifest(path)[2]['status']=='attached' and service.paths(path)[0].exists()
    finally:
        with engine.begin() as conn:
            for table,pk,ident in reversed(created):
                conn.execute(text(f'DELETE FROM {table} WHERE {pk}=:id'),{'id':ident})
