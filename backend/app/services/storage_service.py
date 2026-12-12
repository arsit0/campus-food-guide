from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.core.errors import APIError
from app.services.note_image_deletions import NoteImageDeletions

from app.services.upload_service import upload_error, PURPOSES

PATH = re.compile(r'uploads/(restaurant_cover|dish_image|note_image)/[0-9]{4}/(?:0[1-9]|1[0-2])/[0-9a-f]{32}\.(jpg|png|webp)')
IMAGE_REFERENCES = (('restaurant','cover_image_path','restaurant_id'),
                    ('dish','image_path','dish_id'),
                    ('restaurant_submission','cover_image_path','submission_id'),
                    ('dish_submission','image_path','submission_id'),
                    ('community_note_image','image_path','image_id'))

DIRECTORY_FSYNC_SUPPORTED = os.name == 'posix'


class DirectorySyncError(OSError):
    """Replacement succeeded; preserve the target despite uncertain durability."""
    def __init__(self, destination):
        super().__init__('Atomic replacement completed but directory synchronization failed')
        self.destination = destination


class LocalStorageService:
    def __init__(self, settings):
        self.settings = settings
        self.root = settings.upload_root.resolve()
        self.meta = settings.upload_metadata_root.resolve()
        self.staging = self.root.parent / ('.'+self.root.name+'_staging')
        for directory in (self.root,self.meta,self.staging):
            self.make_directory(directory)
        self.deletions=NoteImageDeletions(self)

    @contextmanager
    def locked(self):
        with (self.meta / '.lock').open('a+b') as handle:
            handle.seek(0,2)
            if handle.tell() == 0:
                handle.write(b'0'); handle.flush()
            handle.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_LOCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_EX)
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
                else:
                    fcntl.flock(handle,fcntl.LOCK_UN)

    def paths(self, image_path):
        if not isinstance(image_path,str) or PATH.fullmatch(image_path) is None:
            raise upload_error(400)
        target = self.root / image_path.removeprefix('uploads/')
        manifest = self.meta / (target.stem+'.json')
        if not target.resolve().is_relative_to(self.root) or not manifest.resolve().is_relative_to(self.meta):
            raise upload_error(400)
        return target, manifest

    @staticmethod
    def sync_directory(directory):
        # Windows does not support this POSIX directory descriptor operation.
        if not DIRECTORY_FSYNC_SUPPORTED:
            return False
        fd = os.open(directory, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return True

    def make_directory(self, directory):
        missing, current = [], directory
        while not current.is_dir():
            missing.append(current)
            current = current.parent
        # Existing directories may be remnants of an interrupted prior call.
        # Replay the whole existing chain, including every entry's parent,
        # before creating children; no in-memory success history is required.
        for existing in reversed((current, *current.parents)):
            self.sync_directory(existing)
        for child in reversed(missing):
            child.mkdir(exist_ok=True)
            self.sync_directory(child)
            self.sync_directory(child.parent)

    def atomic_write(self, destination, data, staging):
        fd, temporary = tempfile.mkstemp(dir=staging)
        replaced = False
        try:
            with os.fdopen(fd,'wb') as handle:
                handle.write(data); handle.flush(); os.fsync(handle.fileno())
            os.replace(temporary,destination)
            replaced = True
            try:
                self.sync_directory(destination.parent)
                if staging.resolve() != destination.parent.resolve():
                    self.sync_directory(staging)
            except OSError as exc:
                raise DirectorySyncError(destination) from exc
        finally:
            if not replaced:
                Path(temporary).unlink(missing_ok=True)

    def write_manifest(self, destination, manifest):
        self.atomic_write(destination,json.dumps(manifest,ensure_ascii=False).encode(),self.meta)

    def save(self, data, extension, mime, reasons, owner_type, owner_id, purpose):
        if purpose not in PURPOSES or owner_type not in ('user','admin'):
            raise upload_error(400)
        now = datetime.now(timezone.utc)
        relative = f'uploads/{purpose}/{now:%Y/%m}/{uuid4().hex}.{extension}'
        target, manifest_path = self.paths(relative)
        manifest = dict(image_path=relative,owner_type=owner_type,owner_id=owner_id,purpose=purpose,
                        uploaded_at=now.isoformat().replace('+00:00','Z'),mime_type=mime,size_bytes=len(data),
                        sha256=sha256(data).hexdigest(),status='temporary',reencode_reasons=reasons)
        with self.locked():
            self.make_directory(target.parent)
            try:
                self.write_manifest(manifest_path,manifest)
                # Manifest first: a process crash can leave a retryable missing-file
                # manifest, but never a publicly stored image without ownership metadata.
                self.atomic_write(target,data,self.staging)
            except DirectorySyncError:
                # A manifest or image was already replaced. Keep recovery data.
                raise
            except Exception:
                # Image first: if deletion fails, preserve a retryable manifest.
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    self.write_manifest(manifest_path,manifest)
                    raise
                manifest_path.unlink(missing_ok=True)
                raise
        return dict(image_path=relative,url=self.settings.upload_public_base_url.rstrip('/')+'/'+relative,
                    mime_type=mime,size_bytes=len(data))

    def read_manifest(self, image_path):
        target, manifest_path = self.paths(image_path)
        try:
            value = json.loads(manifest_path.read_text(encoding='utf-8'))
            expected_mime = {'jpg':'image/jpeg','png':'image/png','webp':'image/webp'}[target.suffix[1:]]
            if (value['image_path'] != image_path or value['purpose'] != image_path.split('/')[1]
                    or value['mime_type'] != expected_mime or value['owner_type'] not in ('user','admin')
                    or type(value['owner_id']) is not int or value['owner_id'] < 1
                    or value['status'] not in ('temporary','attached')):
                raise ValueError()
            return target, manifest_path, value
        except (OSError,ValueError,KeyError,TypeError):
            raise upload_error(400) from None

    def _validate_file(self,target,manifest):
        """Check stored bytes under the caller's existing file lock; never mutate metadata."""
        try:
            expected = manifest['size_bytes']
            if type(expected) is not int or not 0 < expected <= self.settings.upload_max_bytes:
                raise ValueError()
            digest, size = sha256(), 0
            with target.open('rb') as handle:
                if os.fstat(handle.fileno()).st_size != expected:
                    raise ValueError()
                while chunk := handle.read(65536):
                    size += len(chunk)
                    if size > self.settings.upload_max_bytes:
                        raise ValueError()
                    digest.update(chunk)
            if size != expected or digest.hexdigest() != manifest['sha256']:
                raise ValueError()
        except (OSError,ValueError,KeyError,TypeError):
            raise upload_error(400) from None

    def _validate(self,image_path,owner_type,owner_id,purpose):
        target, manifest_path, manifest = self.read_manifest(image_path)
        if (manifest['owner_type'],manifest['owner_id'],manifest['purpose']) != (owner_type,owner_id,purpose):
            raise upload_error(403)
        self.deletions.ensure_not_pending(image_path)
        if manifest['status'] != 'temporary':
            raise upload_error(400)
        self._validate_file(target,manifest)
        return manifest

    def validate_upload_reference(self,image_path,owner_type,owner_id,purpose):
        with self.locked():
            return self._validate(image_path,owner_type,owner_id,purpose)

    def mark_upload_attached(self,image_path):
        with self.locked():
            target, path, manifest = self.read_manifest(image_path)
            self._validate_file(target,manifest)
            manifest['status'] = 'attached'
            self.write_manifest(path,manifest)

    def is_referenced(self,session,image_path,current_reference=None):
        """Current reads under the caller's file lock; exclude only its target record.

        The fixed table/column list is shared with cleanup. DB errors propagate;
        a failed lookup must never authorize a new reference.
        """
        for table,column,primary_key in IMAGE_REFERENCES:
            query = f'SELECT 1 FROM {table} WHERE {column}=:path'
            params = {'path':image_path}
            if current_reference is not None and current_reference[0] == table:
                query += f' AND {primary_key}<>:current_id'
                params['current_id'] = current_reference[1]
            if session.scalar(text(query+' LIMIT 1 FOR SHARE'),params):
                return True
        return False

    @contextmanager
    def reference_lease(self,image_path,owner_type,owner_id,purpose,*,session=None,current_reference=None):
        """Future writers acquire BEFORE DB record locks; commit inside, then mark attached.

        Do not call other locking helpers inside this context. A crash after DB commit
        is repaired by cleanup's current-read reference scan. Business binders pass
        their shared Session so a committed-but-unarchived image cannot be reused.
        current_reference identifies only their own target, allowing an idempotent race.
        """
        with self.locked():
            manifest = self._validate(image_path,owner_type,owner_id,purpose)
            if session is not None and self.is_referenced(session,image_path,current_reference):
                raise APIError(status_code=409,code='CONFLICT',message='图片已被其他记录引用')
            yield manifest
            self._validate_file(self.paths(image_path)[0],manifest)
            manifest['status'] = 'attached'
            self.write_manifest(self.paths(image_path)[1],manifest)

    def discard(self,image_path):
        with self.locked():
            target, path = self.paths(image_path)
            target.unlink(missing_ok=True)
            path.unlink(missing_ok=True)

    @contextmanager
    def batch_reference_lease(self,image_paths,owner_type,owner_id,purpose,*,session):
        if session is None:
            raise ValueError('A shared Session is required')
        with self.locked():
            try:
                if (type(image_paths) is not list or len(image_paths)>9
                        or any(not isinstance(p,str) for p in image_paths) or len(set(image_paths))!=len(image_paths)):
                    raise upload_error(400)
                manifests=[]
                for path in image_paths:
                    manifest=self._validate(path,owner_type,owner_id,purpose)
                    if self.is_referenced(session,path):
                        raise APIError(status_code=409,code='CONFLICT',message='图片已被其他记录引用')
                    manifests.append(manifest)
                yield manifests
            except Exception:
                session.rollback()
                raise
            # The caller committed the entire note before any manifest is archived.
            try:
                for path,manifest in zip(image_paths,manifests):
                    target,metadata=self.paths(path)
                    self._validate_file(target,manifest)
                    manifest['status']='attached'
                    self.write_manifest(metadata,manifest)
            except Exception:
                raise APIError(status_code=500,code='INTERNAL_ERROR',message='服务器内部错误') from None

    def cleanup(self,session,apply=False,now=None):
        cutoff = (now or datetime.now(timezone.utc))-timedelta(hours=self.settings.upload_retention_hours)
        result = dict(candidates=0,deleted=0,repaired=0,errors=0)
        with self.locked():
            try:
                tasks=self.deletions.tasks()
            except APIError:
                tasks=[]
                result['errors']+=1
            if tasks:
                result.update(deletion_tasks=len(tasks),deletion_candidates=0,deletion_paths=0,
                              deletion_completed=0,deletion_cancelled=0)
                for task in tasks:
                    try:
                        outcome=self.deletions.process(session,task,apply=apply)
                        for source,dest in [('candidates','deletion_candidates'),('deleted','deletion_paths'),
                                            ('completed','deletion_completed'),('cancelled','deletion_cancelled'),('errors','errors')]:
                            result[dest]+=outcome[source]
                    except (OSError,APIError,SQLAlchemyError):
                        session.rollback()
                        result['errors']+=1
            for path in self.meta.glob('*.json'):
                try:
                    if not path.resolve().is_relative_to(self.meta):
                        continue
                    raw = json.loads(path.read_text(encoding='utf-8'))
                    target, canonical, manifest = self.read_manifest(raw['image_path'])
                    if canonical != path or manifest['status'] != 'temporary':
                        continue
                    # Only a verified deletion job may remove these files, never TTL.
                    if self.deletions.contains(manifest['image_path']):
                        continue
                    referenced = self.is_referenced(session,manifest['image_path'])
                    if referenced:
                        self._validate_file(target,manifest)
                        if apply:
                            manifest['status'] = 'attached'
                            self.write_manifest(path,manifest)
                            result['repaired'] += 1
                        continue
                    uploaded = datetime.fromisoformat(manifest['uploaded_at'])
                    if uploaded.tzinfo is None:
                        raise ValueError()
                    if uploaded.astimezone(timezone.utc) > cutoff:
                        continue
                    result['candidates'] += 1
                    if apply:
                        target.unlink(missing_ok=True)
                        path.unlink()
                        result['deleted'] += 1
                except (OSError,ValueError,KeyError,TypeError,APIError,SQLAlchemyError) as exc:
                    if isinstance(exc,SQLAlchemyError):
                        session.rollback()
                    result['errors'] += 1
        return result
