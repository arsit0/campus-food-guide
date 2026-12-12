"""Durability ordering and recovery; no wall-clock or power-loss claims."""
import errno
from pathlib import Path
from unittest.mock import Mock

import pytest

import app.services.storage_service as module
from app.services.storage_service import DirectorySyncError, LocalStorageService
from test_upload_unit import upload_settings, image_bytes


@pytest.mark.parametrize('same_directory',[False,True])
def test_atomic_write_file_sync_replace_then_directory_sync(upload_settings,monkeypatch,same_directory):
    service=LocalStorageService(upload_settings)
    destination=service.meta/'target'; destination.write_bytes(b'old')
    staging=destination.parent if same_directory else service.staging
    events=[]; fsync=module.os.fsync; replace=module.os.replace
    def file_sync(fd): events.append('file'); return fsync(fd)
    def replaced(source,target):
        assert events==['file']; replace(source,target); events.append('replace')
    def directory_sync(path):
        assert destination.read_bytes()==b'new'; events.append(path)
    monkeypatch.setattr(module.os,'fsync',file_sync)
    monkeypatch.setattr(module.os,'replace',replaced)
    monkeypatch.setattr(service,'sync_directory',directory_sync)
    service.atomic_write(destination,b'new',staging)
    assert events==['file','replace',destination.parent]+([] if same_directory else [staging])


def test_posix_directory_descriptor_is_synced_and_closed(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'DIRECTORY_FSYNC_SUPPORTED',True)
    opened=Mock(return_value=123); synced=Mock(); closed=Mock()
    monkeypatch.setattr(module.os,'open',opened)
    monkeypatch.setattr(module.os,'fsync',synced)
    monkeypatch.setattr(module.os,'close',closed)
    assert LocalStorageService.sync_directory(tmp_path) is True
    opened.assert_called_once_with(tmp_path,module.os.O_RDONLY|getattr(module.os,'O_DIRECTORY',0))
    synced.assert_called_once_with(123); closed.assert_called_once_with(123)


def test_posix_directory_failure_closes_descriptor(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'DIRECTORY_FSYNC_SUPPORTED',True)
    monkeypatch.setattr(module.os,'open',Mock(return_value=123))
    monkeypatch.setattr(module.os,'fsync',Mock(side_effect=OSError('sync failed')))
    closed=Mock(); monkeypatch.setattr(module.os,'close',closed)
    with pytest.raises(OSError): LocalStorageService.sync_directory(tmp_path)
    closed.assert_called_once_with(123)


def test_windows_strategy_skips_unsupported_directory_open(upload_settings,monkeypatch):
    monkeypatch.setattr(module,'DIRECTORY_FSYNC_SUPPORTED',False)
    opened=module.os.open; fsync=module.os.fsync; file_syncs=[]
    def guarded(path,*args,**kwargs):
        assert not Path(path).is_dir(), 'Windows strategy must not open a directory'
        return opened(path,*args,**kwargs)
    def tracked(fd): file_syncs.append(fd); return fsync(fd)
    monkeypatch.setattr(module.os,'open',guarded); monkeypatch.setattr(module.os,'fsync',tracked)
    service=LocalStorageService(upload_settings)
    result=service.save(image_bytes(),'png','image/png',[],'user',1,'note_image')
    target,meta,value=service.read_manifest(result['image_path'])
    assert target.exists() and meta.exists() and value['status']=='temporary'
    assert len(file_syncs)==2 and service.sync_directory(service.meta) is False


@pytest.mark.parametrize('failure',['file_sync','replace'])
def test_pre_replace_failure_preserves_old_target_and_cleans_temp(upload_settings,monkeypatch,failure):
    service=LocalStorageService(upload_settings); destination=service.meta/'target'; destination.write_bytes(b'old')
    def fail(*args): raise OSError(errno.EXDEV,'synthetic pre-replace failure')
    monkeypatch.setattr(module.os,'fsync' if failure=='file_sync' else 'replace',fail)
    with pytest.raises(OSError): service.atomic_write(destination,b'new',service.staging)
    assert destination.read_bytes()==b'old' and list(service.staging.iterdir())==[]


@pytest.mark.parametrize('failed_directory',['destination','staging'])
def test_post_replace_sync_failure_preserves_new_target(upload_settings,monkeypatch,failed_directory):
    service=LocalStorageService(upload_settings); destination=service.meta/'target'; destination.write_bytes(b'old')
    denied=destination.parent if failed_directory=='destination' else service.staging
    def fail(path):
        assert destination.read_bytes()==b'new'
        if path==denied: raise OSError('synthetic directory sync failure')
    monkeypatch.setattr(service,'sync_directory',fail)
    with pytest.raises(DirectorySyncError) as error: service.atomic_write(destination,b'new',service.staging)
    assert error.value.destination==destination and destination.read_bytes()==b'new'
    assert list(service.staging.iterdir())==[]


@pytest.mark.parametrize('stage',['manifest','image'])
def test_upload_post_replace_failure_preserves_recovery_metadata(upload_settings,monkeypatch,stage):
    service=LocalStorageService(upload_settings); original=service.atomic_write; destination=None
    def tracked(path,data,staging):
        nonlocal destination
        destination=path
        return original(path,data,staging)
    def fail(directory):
        if destination is not None and ((stage=='manifest' and destination.parent==service.meta) or
                                        (stage=='image' and destination.suffix=='.png')):
            raise OSError('synthetic directory sync failure')
    monkeypatch.setattr(service,'atomic_write',tracked); monkeypatch.setattr(service,'sync_directory',fail)
    with pytest.raises(DirectorySyncError): service.save(image_bytes(),'png','image/png',[],'user',1,'note_image')
    manifests=list(service.meta.glob('*.json')); assert len(manifests)==1
    import json
    value=json.loads(manifests[0].read_bytes())
    target,meta,read=service.read_manifest(value['image_path'])
    assert read['status']=='temporary' and meta.exists() and target.exists()==(stage=='image')
    if target.exists(): assert target.read_bytes()==image_bytes()


def test_manifest_replace_failure_keeps_new_manifest(upload_settings,monkeypatch):
    service=LocalStorageService(upload_settings)
    path=service.save(image_bytes(),'png','image/png',[],'user',1,'note_image')['image_path']
    target,meta,value=service.read_manifest(path); value['status']='attached'
    def fail(*args): raise OSError('synthetic directory sync failure')
    monkeypatch.setattr(service,'sync_directory',fail)
    with pytest.raises(DirectorySyncError): service.write_manifest(meta,value)
    assert target.exists() and service.read_manifest(path)[2]['status']=='attached'


def test_new_directories_sync_their_entries_and_parents(upload_settings,monkeypatch):
    service=LocalStorageService(upload_settings); events=[]
    def sync(path): assert path.is_dir(); events.append(path)
    monkeypatch.setattr(service,'sync_directory',sync)
    directory=service.root/'new'/'child'; service.make_directory(directory)
    assert events==list(reversed((service.root,*service.root.parents)))+[
        directory.parent,service.root,directory,directory.parent]


def test_native_directory_sync_platform_boundary(upload_settings):
    service=LocalStorageService(upload_settings)
    assert service.sync_directory(service.meta) is module.DIRECTORY_FSYNC_SUPPORTED


@pytest.mark.parametrize('failed_level',['year','month'])
def test_directory_retry_resyncs_existing_ancestors_before_atomic_write(upload_settings,monkeypatch,failed_level):
    service=LocalStorageService(upload_settings)
    year=service.root/'year'; month=year/'month'
    created=year if failed_level=='year' else month
    denied=created.parent
    def fail_after_creation(path):
        if path==denied and created.is_dir():
            raise OSError('synthetic parent sync failure after mkdir')
    with monkeypatch.context() as patch:
        patch.setattr(service,'sync_directory',fail_after_creation)
        with pytest.raises(OSError,match='parent sync failure'):
            service.make_directory(month)
    assert year.is_dir() and month.is_dir()==(failed_level=='month')

    # A fresh service has no memory of the failed call; recovery relies on disk.
    retry=LocalStorageService(upload_settings)
    events=[]; sync=retry.sync_directory
    def tracked(path):
        events.append(path)
        return sync(path)
    with monkeypatch.context() as patch:
        patch.setattr(retry,'sync_directory',tracked)
        retry.make_directory(month)
    assert service.root in events and denied in events and month.is_dir()
    assert events.index(service.root)<events.index(year)
    assert events.count(denied)>=1

    destination=month/'image'; events=[]
    fsync,replace=module.os.fsync,module.os.replace
    def file_sync(fd): events.append('file'); return fsync(fd)
    def replaced(source,target):
        assert events==['file']; replace(source,target); events.append('replace')
    def directory_sync(path):
        assert destination.read_bytes()==b'recovered'; events.append(path)
    with monkeypatch.context() as patch:
        patch.setattr(module.os,'fsync',file_sync)
        patch.setattr(module.os,'replace',replaced)
        patch.setattr(retry,'sync_directory',directory_sync)
        retry.atomic_write(destination,b'recovered',retry.staging)
    assert events==['file','replace',month,retry.staging]
