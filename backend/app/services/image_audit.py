"""Inventory only. Never trust arbitrary DB strings or filenames as report paths."""
from collections import Counter, defaultdict
from hashlib import sha256
import os
from pathlib import Path
import re

from sqlalchemy import text

from app.core.errors import APIError
from app.services.image_identity import binding, read_json
from app.services.storage_service import IMAGE_REFERENCES, PATH


def references(session):
    by_path = defaultdict(list)
    for table, column, key in IMAGE_REFERENCES:
        if table == 'community_note_image':
            extra = 'i.note_id, n.user_id, n.deleted_at'
            join = 'LEFT JOIN community_note n ON n.note_id=i.note_id'
        elif table.endswith('_submission'):
            extra = 'i.user_id, i.status, i.approved_' + table.removesuffix('_submission') + '_id AS formal_id'
            join = ''
        else:
            extra, join = 'i.created_by, i.updated_by', ''
        query = (f'SELECT i.{key} AS record_id, i.{column} AS path, {extra} '
                 f'FROM {table} i {join} WHERE i.{column} IS NOT NULL ORDER BY i.{key}')
        for row in session.execute(text(query)).mappings():
            by_path[row['path']].append(dict(row, table=table))
    return by_path


def inherited(rows):
    if len(rows) != 2:
        return False
    formal, submission = rows  # Fixed order of IMAGE_REFERENCES.
    return (formal['table'] in ('restaurant', 'dish')
            and submission['table'] == formal['table'] + '_submission'
            and submission['status'] == 'approved'
            and submission['formal_id'] == formal['record_id'])


def inventory(session, storage):
    issues, counts, temporary = [], Counter(), []
    stats = dict(references=0, files=0, manifests=0, deletion_tasks=0, inherited_pairs=0,
                 temporary=0, attached=0, v1=0, v2=0, unreferenced_files=0, unreferenced_manifests=0)

    def report(code, location, rows=()):
        counts[code] += 1
        issues.append(dict(code=code, path=location, records=[
            dict(table=row['table'], id=row['record_id'],
                 **({'note_id': row['note_id']} if 'note_id' in row else {})) for row in rows]))

    def opaque(raw):
        return 'invalid/' + sha256(raw.encode('utf-8', 'replace')).hexdigest()[:16]

    def metadata_name(path):
        return path.name if re.fullmatch('[a-f0-9]{32}\\.json', path.name) else opaque(path.name)

    with storage.locked():
        refs = references(session)
        stats['references'] = sum(map(len, refs.values()))
        admins = set(session.scalars(text('SELECT user_id FROM admin_credential')))
        paths = set(refs)
        files, manifests = set(), set()

        def walk_error(error):
            raise error

        if storage.root.exists():
            for parent, dirs, names in os.walk(storage.root, onerror=walk_error):
                directory = Path(parent)
                for name in dirs.copy():
                    child = directory / name
                    if child.is_symlink() or child.resolve() != child:
                        dirs.remove(name)
                        report('unsafe_directory', opaque(str(child.relative_to(storage.root))))
                for name in names:
                    path = 'uploads/' + (directory / name).relative_to(storage.root).as_posix()
                    files.add(path)
                    paths.add(path)
        stats['files'] = len(files)
        stats['unreferenced_files'] = len(files - set(refs))

        if storage.meta.exists():
            for meta in sorted(storage.meta.iterdir()):
                if meta.suffix != '.json':
                    continue
                stats['manifests'] += 1
                try:
                    if meta.is_symlink() or meta.resolve() != meta:
                        raise ValueError()
                    value = read_json(meta)
                    path = value['image_path']
                    if storage.paths(path)[1] != meta:
                        raise ValueError()
                except (OSError, ValueError, KeyError, TypeError, RuntimeError, APIError):
                    report('invalid_metadata_file', 'metadata/' + metadata_name(meta))
                    continue
                manifests.add(path)
                paths.add(path)
        stats['unreferenced_manifests'] = len(manifests - set(refs))

        for path in sorted(paths):
            rows = refs.get(path, [])
            location = path if PATH.fullmatch(path) else opaque(path)
            shared = inherited(rows)
            if shared:
                stats['inherited_pairs'] += 1
            elif len(rows) > 1:
                report('duplicate_reference', location, rows)
            try:
                target, meta = storage.paths(path)
            except (APIError, RuntimeError, OSError):
                report('invalid_path', location, rows)
                continue
            if path not in files:
                report('missing_file', path, rows)
            if not meta.exists():
                report('missing_manifest', path, rows)
                if not rows:
                    report('unreferenced_file', path)
                continue
            try:
                raw = read_json(meta)
                if raw.get('image_path') != path:
                    report('path_mismatch', path, rows)
                    continue
                _, _, value = storage.read_manifest(path)
            except (OSError, ValueError, APIError):
                report('invalid_manifest', path, rows)
                continue
            stats[value['status']] += 1
            stats['v' + str(value.get('manifest_version', 1))] += 1
            if path in files:
                try:
                    size = target.stat().st_size
                    if max(size, value['size_bytes']) > storage.settings.upload_max_bytes:
                        report('size_limit', path, rows)
                    elif size != value['size_bytes']:
                        report('size_mismatch', path, rows)
                    else:
                        storage._validate_file(target, value)
                except APIError:
                    report('digest_or_read_error', path, rows)
                except OSError:
                    report('file_read_error', path, rows)
            if rows and value['status'] != 'attached':
                report('referenced_temporary', path, rows)
            if not rows and value['status'] == 'temporary':
                temporary.append(path)
            if not rows and value['status'] == 'attached':
                report('unreferenced_manifest', path)
                if path in files:
                    report('unreferenced_file', path)
            for row in rows:
                table = row['table']
                purpose = ('restaurant_cover' if table.startswith('restaurant') else
                           'dish_image' if table.startswith('dish') else 'note_image')
                if purpose != value['purpose']:
                    report('purpose_mismatch', path, [row])
                if table == 'community_note_image':
                    if row['deleted_at'] is not None:
                        report('deleted_note_reference', path, [row])
                    if 'binding' in value and value['binding'] != binding(row['note_id'], row['record_id']):
                        report('binding_mismatch', path, [row])
                if 'user_id' in row:
                    if value['owner_type'] != 'user' or value['owner_id'] != row['user_id']:
                        report('owner_mismatch', path, [row])
                elif not shared:
                    if value['owner_type'] != 'admin' or value['owner_id'] not in admins:
                        report('owner_mismatch', path, [row])
                    elif value['owner_id'] not in (row['created_by'], row['updated_by']):
                        report('owner_unverified', path, [row])

        for task_path in storage.deletions.tasks():
            stats['deletion_tasks'] += 1
            location = 'deletions/' + metadata_name(task_path)
            try:
                task = storage.deletions.read(task_path)
                code = 'legacy_task' if task['version'] == 1 else 'pending_task'
                report(code, location, [dict(table='community_note', record_id=task['note_id'])])
            except APIError:
                report('invalid_task', location)
    return dict(summary=stats, counts=dict(counts), errors=len(issues), issues=issues, unreferenced_temporary=temporary)
