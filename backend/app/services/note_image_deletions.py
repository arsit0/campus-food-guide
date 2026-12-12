"""Private durable deletion jobs; every method runs under the storage file lock."""
from datetime import datetime, timezone
import json
import re
from uuid import uuid4

from sqlalchemy import text

from app.core.errors import APIError
from app.services.upload_service import upload_error


class NoteImageDeletions:
    def __init__(self,storage):
        self.storage=storage
        self.root=storage.meta/'deletions'

    def tasks(self):
        try:
            if not self.root.resolve().is_relative_to(self.storage.meta):
                raise ValueError()
            try:
                return sorted(path for path in self.root.iterdir() if path.suffix=='.json')
            except FileNotFoundError:
                return []
        except (OSError,ValueError):
            raise upload_error(400) from None

    def validate_paths(self,paths):
        if type(paths) is not list or len(paths)>9 or any(not isinstance(p,str) for p in paths) or len(set(paths))!=len(paths):
            raise upload_error(400)
        for path in paths:
            self.storage.paths(path)
            if not path.startswith('uploads/note_image/'):
                raise upload_error(400)

    def read(self,path):
        try:
            if (path.parent!=self.root or not path.resolve().is_relative_to(self.storage.meta)
                    or re.fullmatch(r'[0-9a-f]{32}\.json',path.name) is None):
                raise ValueError()
            task=json.loads(path.read_text(encoding='utf-8'))
            if set(task)!={'version','note_id','owner_id','image_paths','created_at'} or type(task['version']) is not int or task['version']!=1:
                raise ValueError()
            if any(type(task[k]) is not int or not 1<=task[k]<=18446744073709551615 for k in ('note_id','owner_id')):
                raise ValueError()
            if datetime.fromisoformat(task['created_at']).tzinfo is None:
                raise ValueError()
            self.validate_paths(task['image_paths'])
            return task
        except (OSError,ValueError,KeyError,TypeError):
            raise upload_error(400) from None

    def contains(self,image_path):
        if not image_path.startswith('uploads/note_image/'):
            return False
        return any(image_path in self.read(task)['image_paths'] for task in self.tasks())

    def ensure_not_pending(self,image_path):
        try:
            pending=self.contains(image_path)
        except APIError:
            pending=True  # Corrupt jobs cannot authorize a possibly destructive rebind.
        if pending:
            raise APIError(status_code=409,code='CONFLICT',message='图片正在等待删除')

    def create(self,note_id,owner_id,paths):
        self.tasks()  # Validate the private directory containment before writing.
        self.validate_paths(paths)
        task=dict(version=1,note_id=note_id,owner_id=owner_id,image_paths=paths,
                  created_at=datetime.now(timezone.utc).isoformat().replace('+00:00','Z'))
        self.storage.make_directory(self.root)
        path=self.root/(uuid4().hex+'.json')
        self.storage.atomic_write(path,json.dumps(task).encode('utf-8'),self.root)
        return path

    def process(self,session,path,*,apply):
        task=self.read(path)
        result=dict(candidates=0,deleted=0,completed=0,cancelled=0,errors=0)
        row=session.execute(text('SELECT user_id,deleted_at FROM community_note WHERE note_id=:id FOR SHARE'),
                            {'id':task['note_id']}).mappings().first()
        if row is None or row['user_id']!=task['owner_id']:
            result['errors']+=1
            return result
        if row['deleted_at'] is None:
            # The business transaction did not commit. Never touch valid note files.
            if apply:
                path.unlink()
                result['cancelled']=1
            return result
        for image_path in task['image_paths']:
            try:
                if self.storage.is_referenced(session,image_path):
                    result['errors']+=1
                    continue
                target,manifest=self.storage.paths(image_path)
                try:
                    manifest.lstat()
                except FileNotFoundError:
                    try:
                        target.lstat()
                    except FileNotFoundError:
                        pass  # Both absent: a safely completed prior attempt.
                    else:
                        raise upload_error(400)
                else:
                    _,_,value=self.storage.read_manifest(image_path)
                    if (value['image_path'],value['owner_type'],value['owner_id'],value['purpose']) != (
                            image_path,'user',task['owner_id'],'note_image'):
                        raise upload_error(400)
                result['candidates']+=1
                if apply:
                    target.unlink(missing_ok=True)
                    manifest.unlink(missing_ok=True)
                    result['deleted']+=1  # Successfully absent paths, including retries.
            except (OSError,APIError):
                result['errors']+=1
        if apply and not result['errors']:
            path.unlink()
            result['completed']=1
        return result
