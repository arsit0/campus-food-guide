"""Private storage identities. Never infer a binding from a path or a client ID."""
from datetime import datetime
import json
import re

from sqlalchemy import text

from app.services.upload_service import upload_error


def positive_id(value):
    return type(value) is int and 1 <= value <= 18446744073709551615


def read_json(path):
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError('Duplicate key')
        return fields

    if not path.is_file():
        raise ValueError()
    try:
        value = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except RecursionError:
        raise ValueError() from None


def timestamp(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError()
    return result


def binding(note_id, image_id):
    if not positive_id(note_id) or not positive_id(image_id):
        raise ValueError()
    return dict(resource_type='community_note_image', resource_id=image_id, parent_id=note_id)


def check_metadata(value):
    version = value.get('manifest_version', 1)
    if (type(version) is not int or version not in (1, 2)
            or not positive_id(value['owner_id'])
            or not positive_id(value['size_bytes'])
            or not re.fullmatch('[0-9a-f]{64}', value['sha256'])
            or not isinstance(value['reencode_reasons'], list)
            or not all(isinstance(reason, str) for reason in value['reencode_reasons'])):
        raise ValueError()
    timestamp(value['uploaded_at'])
    if version == 1:
        if 'binding' in value:
            raise ValueError()
        return
    identity = value['binding']
    if (value['purpose'] != 'note_image' or value['owner_type'] != 'user'
            or value['status'] != 'attached'
            or identity != binding(identity['parent_id'], identity['resource_id'])):
        raise ValueError()


def current_note_binding(session, path, owner_id):
    rows = session.execute(text("""
        SELECT i.image_id, i.note_id, i.image_path, n.user_id, n.deleted_at
        FROM community_note_image i JOIN community_note n ON n.note_id=i.note_id
        WHERE i.image_path=:path LIMIT 2 FOR SHARE
    """), {'path': path}).all()
    if (len(rows) != 1 or rows[0].image_path != path or rows[0].user_id != owner_id
            or rows[0].deleted_at is not None):
        raise upload_error(400)
    return binding(rows[0].note_id, rows[0].image_id)
