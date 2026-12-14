from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.core.errors import APIError
from app.services.note_image_deletions import NoteImageDeletions, deletion_metrics
from app.services.image_identity import binding, check_metadata, current_note_binding, read_json, timestamp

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
    def __init__(self, settings, *, read_only=False):
        self.read_only = read_only
        self.settings = settings
        self.root = settings.upload_root.resolve()
        self.meta = settings.upload_metadata_root.resolve()
        self.staging = self.root.parent / ('.'+self.root.name+'_staging')
        if not read_only:
            for directory in (self.root,self.meta,self.staging):
                self.make_directory(directory)
        self.deletions=NoteImageDeletions(self)

    @contextmanager
    def locked(self):
        lock = self.meta / '.lock'
        if lock.is_symlink():
            raise OSError('Invalid storage lock')
        if self.read_only and not lock.exists():
            # A new storage root may have no lock yet. Never create it for inspection.
            yield
            return
        with lock.open('rb' if self.read_only else 'a+b') as handle:
            handle.seek(0,2)
            if not self.read_only and handle.tell() == 0:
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
        try:
            if (target.resolve() != target or manifest.resolve() != manifest
                    or target.is_symlink() or manifest.is_symlink()):
                raise upload_error(400)
        except (OSError, RuntimeError):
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

    def durable_unlink(self, path, *, recovery=None):
        """Replay the barrier even when an earlier attempt already unlinked the file."""
        path.unlink(missing_ok=True)
        try:
            self.sync_directory(path.parent)
        except OSError:
            # The final job is its own recovery record. Restore it on a failed barrier.
            # atomic_write keeps the replacement even if the second barrier also fails.
            if recovery is not None:
                self.atomic_write(path, recovery, path.parent)
            raise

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
                    self.durable_unlink(target)
                except OSError:
                    self.write_manifest(manifest_path,manifest)
                    raise
                self.durable_unlink(manifest_path)
                raise
        return dict(image_path=relative,url=self.settings.upload_public_base_url.rstrip('/')+'/'+relative,
                    mime_type=mime,size_bytes=len(data))

    def read_manifest(self, image_path):
        target, manifest_path = self.paths(image_path)
        try:
            value = read_json(manifest_path)
            check_metadata(value)
            expected_mime = {'jpg':'image/jpeg','png':'image/png','webp':'image/webp'}[target.suffix[1:]]
            if (value['image_path'] != image_path or value['purpose'] != image_path.split('/')[1]
                    or value['mime_type'] != expected_mime or value['owner_type'] not in ('user','admin')
                    or type(value['owner_id']) is not int or value['owner_id'] < 1
                    or value['status'] not in ('temporary','attached')):
                raise ValueError()
            return target, manifest_path, value
        except (OSError,ValueError,KeyError,TypeError,OverflowError):
            raise upload_error(400) from None

    def _validate_file(self,target,manifest):
        """Check stored bytes under the caller's existing file lock; never mutate metadata."""
        try:
            expected = manifest['size_bytes']
            if type(expected) is not int or not 0 < expected <= self.settings.upload_max_bytes:
                raise ValueError()
            digest, size = sha256(), 0
            if not target.is_file():
                raise ValueError()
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
        except (OSError,ValueError,KeyError,TypeError,OverflowError):
            raise upload_error(400) from None

    def verify_note_set(self, session, note, images):
        expected = [(image['image_id'], image['image_path']) for image in images]
        for image in images:
            self.verify_note_image(session, note, image)
        # A missing last (or only) row is indistinguishable from a text-only note
        # in SQL. Check the reverse V2 links before approving it.
        for meta in self.meta.iterdir():
            if meta.suffix != '.json' or meta.is_symlink():
                continue
            try:
                value = read_json(meta)
            except ValueError:
                # Unattributable metadata belongs in the inventory report.
                continue
            identity = value.get('binding')
            if (isinstance(identity, dict) and identity.get('parent_id') == note.note_id
                    and (identity.get('resource_id'), value.get('image_path')) not in expected):
                raise upload_error(400)

    def verify_note_image(self, session, note, image, *, upgrade=False):
        """Caller holds the storage lock and current note/image rows."""
        path = image['image_path']
        target, meta, value = self.read_manifest(path)
        identity = binding(note.note_id, image['image_id'])
        if (value['owner_type'] != 'user' or value['owner_id'] != note.user_id
                or value['purpose'] != 'note_image'
                or value.get('binding', identity) != identity):
            raise upload_error(400)
        self._validate_file(target, value)
        # V2 deletions check all remaining references after the DB commit.
        if not upgrade or 'binding' not in value:
            if self.is_referenced(session, path, ('community_note_image', image['image_id'])):
                raise upload_error(400)
        if upgrade and 'binding' not in value:
            self.write_manifest(meta, dict(value, manifest_version=2, status='attached', binding=identity))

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
            self.durable_unlink(target)
            self.durable_unlink(path)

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
                # Populated only from the flushed, server-generated ORM identities.
                image_ids = {}
                yield image_ids
            except Exception:
                session.rollback()
                raise
            # The caller committed the entire note before any manifest is archived.
            try:
                for path,manifest in zip(image_paths,manifests):
                    target,metadata=self.paths(path)
                    self._validate_file(target,manifest)
                    identity = binding(*image_ids[path])
                    manifest.update(status='attached', manifest_version=2, binding=identity)
                    self.write_manifest(metadata,manifest)
            except Exception:
                logging.getLogger('app.notes').error('Note committed, image archival incomplete')
                raise APIError(status_code=500,code='INTERNAL_ERROR',message='服务器内部错误') from None

    def cleanup(self, session, apply=False, now=None):
        if apply and self.read_only:
            raise ValueError('Read-only storage')
        now = now or datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=self.settings.upload_retention_hours)
        result = dict(candidates=0, deleted=0, repaired=0, errors=0)
        with self.locked():
            try:
                tasks = self.deletions.tasks()
            except APIError:
                return result | deletion_metrics() | dict(errors=1, deletion_errors=1)
            if tasks:
                result.update(deletion_metrics(), deletion_tasks=len(tasks))
            protected = self.deletions.legacy_paths(tasks)
            for task in tasks:
                try:
                    created = timestamp(self.deletions.read(task)['created_at'])
                    age = int((now - created).total_seconds())
                    result['oldest_task_age_seconds'] = max(result['oldest_task_age_seconds'], age)
                    outcome = self.deletions.process(session, task, apply=apply, protected=protected)
                    result['deletion_candidates'] += outcome['candidates']
                    result['deletion_paths'] += outcome['deleted']
                    result['deletion_completed'] += outcome['completed']
                    result['deletion_cancelled'] += outcome['cancelled']
                    result['deletion_errors'] += outcome['errors']
                except (OSError, APIError, SQLAlchemyError, OverflowError):
                    session.rollback()
                    result['deletion_errors'] += 1
            result['errors'] += result.get('deletion_errors', 0)
            entries = self.meta.iterdir() if self.meta.exists() else ()
            for path in entries:
                if path.suffix != '.json':
                    continue
                try:
                    if path.is_symlink() or path.resolve() != path:
                        raise ValueError()
                    raw = read_json(path)
                    target, canonical, manifest = self.read_manifest(raw['image_path'])
                    if canonical != path:
                        raise ValueError()
                    if manifest['status'] != 'temporary':
                        continue
                    relative = manifest['image_path']
                    if self.deletions.contains(relative):
                        continue
                    if self.is_referenced(session, relative):
                        self._validate_file(target, manifest)
                        if manifest['purpose'] == 'note_image':
                            if manifest['owner_type'] != 'user':
                                raise upload_error(400)
                            identity = current_note_binding(session, relative, manifest['owner_id'])
                            if self.is_referenced(session, relative, ('community_note_image', identity['resource_id'])):
                                raise upload_error(400)
                            manifest.update(manifest_version=2, binding=identity)
                        if apply:
                            manifest['status'] = 'attached'
                            self.write_manifest(path, manifest)
                            result['repaired'] += 1
                        continue
                    if timestamp(manifest['uploaded_at']) > cutoff:
                        continue
                    if target.exists():
                        self._validate_file(target, manifest)
                    result['candidates'] += 1
                    if apply:
                        self.durable_unlink(target)
                        self.durable_unlink(path)
                        result['deleted'] += 1
                except (OSError, ValueError, KeyError, TypeError, APIError, SQLAlchemyError, OverflowError) as exc:
                    if isinstance(exc, SQLAlchemyError):
                        session.rollback()
                    result['errors'] += 1
        return result
