"""Private durable deletion jobs. The caller holds the global storage lock."""
from datetime import datetime, timezone
import json
import re
from uuid import uuid4

from sqlalchemy import text

from app.core.errors import APIError
from app.services.image_identity import binding, positive_id, read_json, timestamp
from app.services.upload_service import upload_error


def deletion_metrics():
    return dict(deletion_tasks=0, deletion_candidates=0, deletion_paths=0,
                deletion_completed=0, deletion_cancelled=0, deletion_errors=0,
                oldest_task_age_seconds=0)


class NoteImageDeletions:
    def __init__(self, storage):
        self.storage = storage
        self.root = storage.meta / 'deletions'

    def tasks(self):
        try:
            if self.root.is_symlink() or self.root.resolve() != self.root:
                raise ValueError()
            return sorted(path for path in self.root.iterdir() if path.suffix == '.json')
        except FileNotFoundError:
            return []
        except (RuntimeError, OSError, ValueError):
            raise upload_error(400) from None

    @staticmethod
    def paths(task):
        if task['version'] == 1:
            return task['image_paths']
        return [image['image_path'] for image in task['images']]

    def validate(self, task):
        version = task['version']
        field = 'images' if version == 2 else 'image_paths'
        if (type(version) is not int or version not in (1, 2)
                or set(task) != {'version', 'note_id', 'owner_id', field, 'created_at'}
                or not positive_id(task['note_id']) or not positive_id(task['owner_id'])
                or type(task[field]) is not list or len(task[field]) > 9):
            raise ValueError()
        timestamp(task['created_at'])
        if version == 2:
            seen = set()
            for image in task['images']:
                if (not isinstance(image, dict) or set(image) != {'image_id', 'image_path'}
                        or not positive_id(image['image_id']) or image['image_id'] in seen):
                    raise ValueError()
                seen.add(image['image_id'])
        paths = self.paths(task)
        if len(set(paths)) != len(paths):
            raise ValueError()
        for path in paths:
            self.storage.paths(path)
            if not path.startswith('uploads/note_image/'):
                raise ValueError()

    def read(self, path):
        try:
            if (path.parent != self.root or path.resolve() != path or path.is_symlink()
                    or not re.fullmatch(r'[0-9a-f]{32}\.json', path.name)):
                raise ValueError()
            task = read_json(path)
            self.validate(task)
            return task
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, OverflowError):
            raise upload_error(400) from None

    def contains(self, image_path):
        if not image_path.startswith('uploads/note_image/'):
            return False
        return any(image_path in self.paths(self.read(task)) for task in self.tasks())

    def ensure_not_pending(self, image_path):
        try:
            pending = self.contains(image_path)
        except APIError:
            pending = True
        if pending:
            raise APIError(status_code=409, code='CONFLICT', message='图片正在等待删除')

    def create(self, note_id, owner_id, images):
        self.tasks()
        task = dict(version=2, note_id=note_id, owner_id=owner_id, images=images,
                    created_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'))
        self.validate(task)
        self.storage.make_directory(self.root)
        path = self.root / (uuid4().hex + '.json')
        self.storage.atomic_write(path, json.dumps(task).encode(), self.root)
        return path

    def verify_absent_or_bound(self, session, task, image):
        path = image['image_path']
        if (self.storage.is_referenced(session, path)
                or session.scalar(text('SELECT 1 FROM community_note_image WHERE image_id=:id FOR SHARE'),
                                  {'id': image['image_id']})):
            raise upload_error(400)
        target, meta = self.storage.paths(path)
        try:
            meta.lstat()
        except FileNotFoundError:
            try:
                target.lstat()
            except FileNotFoundError:
                return target, meta  # Already removed by a prior attempt.
            raise upload_error(400)
        _, _, value = self.storage.read_manifest(path)
        if (value['owner_type'] != 'user' or value['owner_id'] != task['owner_id']
                or value['purpose'] != 'note_image'
                or value.get('binding') != binding(task['note_id'], image['image_id'])):
            raise upload_error(400)
        try:
            target.lstat()
        except FileNotFoundError:
            return target, meta  # Interrupted after unlink, before metadata removal.
        self.storage._validate_file(target, value)
        return target, meta

    def legacy_paths(self, tasks):
        protected = set()
        for path in tasks:
            try:
                task = self.read(path)
            except APIError:
                # Reported separately. A malformed job cannot authorize any unlink.
                continue
            if task['version'] == 1:
                protected.update(task['image_paths'])
        return protected

    def process(self, session, path, *, apply, protected=None):
        task = self.read(path)
        if task['version'] == 1:
            # Original image IDs are unavailable. Quarantine in place, including TTL protection.
            raise upload_error(400)
        result = dict(candidates=0, deleted=0, completed=0, cancelled=0, errors=0)
        row = session.execute(text('SELECT user_id,deleted_at FROM community_note WHERE note_id=:id FOR SHARE'),
                              {'id': task['note_id']}).mappings().first()
        if row is None or row['user_id'] != task['owner_id']:
            raise upload_error(400)
        if row['deleted_at'] is None:
            live = session.execute(text('SELECT image_id,image_path FROM community_note_image '
                                        'WHERE note_id=:id ORDER BY sort_order FOR SHARE'),
                                   {'id': task['note_id']}).mappings().all()
            if live != task['images']:
                raise upload_error(400)
            if apply:
                self.storage.durable_unlink(path, recovery=path.read_bytes())
                result['cancelled'] = 1
            return result

        if protected is None:
            protected = self.legacy_paths(self.tasks())
        for image in task['images']:
            try:
                if image['image_path'] in protected:
                    raise upload_error(400)
                target, meta = self.verify_absent_or_bound(session, task, image)
                result['candidates'] += 1
                if apply:
                    self.storage.durable_unlink(target)
                    self.storage.durable_unlink(meta)
                    result['deleted'] += 1
            except (OSError, APIError):
                result['errors'] += 1
        if apply and not result['errors']:
            self.storage.durable_unlink(path, recovery=path.read_bytes())
            result['completed'] = 1
        return result
