from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from threading import Event

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.cli import audit_images
from app.repositories.note_repository import NoteRepository
from app.services.image_identity import binding
from app.services.note_service import NoteService
from app.services.storage_service import LocalStorageService
from test_admin_auth_api import admin_db, pytestmark
from test_admin_management_api import management
from test_admin_review_api import decide, new_submission, request, review, second_admin
from test_note_deletions import cli, deferred_delete, snapshot
from test_notes_api import create, mutate, notes, storage, upload
from test_submissions_api import submissions


def audit(f, monkeypatch, capsys):
    monkeypatch.setattr(audit_images, 'get_settings', lambda: f.settings)
    monkeypatch.setattr(audit_images, 'get_session_factory', lambda: lambda: Session(f.engine))
    before = snapshot(f)
    code = audit_images.main([])
    out = capsys.readouterr().out
    assert snapshot(f) == before and str(f.settings.upload_root) not in out and f.token not in out
    return code, json.loads(out)


def clear_placeholders(f):
    with f.engine.begin() as conn:
        restaurant, dish = f.m['restaurant'], f.m['dish']
        conn.execute(update(restaurant).where(restaurant.restaurant_id.in_(f.rs)).values(cover_image_path=None))
        conn.execute(update(dish).where(dish.dish_id.in_(f.ds)).values(image_path=None))


def test_inventory_all_five_references_and_inheritance(review, monkeypatch, capsys):
    f = review
    code, baseline = audit(f, monkeypatch, capsys)
    assert code == 1 and baseline['counts'] == dict(invalid_path=2, duplicate_reference=2)
    assert baseline['summary']['references'] == 7
    clear_placeholders(f)
    for kind in ('restaurant', 'dish'):
        sid, _ = new_submission(f, kind, with_image=True)
        decide(f, kind, sid, 'approve')
    create(f, [upload(f)])
    code, result = audit(f, monkeypatch, capsys)
    assert code == 0, result
    assert result['summary']['references'] == 5 and result['summary']['inherited_pairs'] == 2
    assert result['summary']['v2'] == 1 and result['summary']['v1'] == 2


@pytest.mark.parametrize('damage,category', [
    ('digest', 'digest_or_read_error'), ('file', 'missing_file'), ('bytes', 'size_mismatch'),
    ('owner', 'owner_mismatch'), ('manifest', 'missing_manifest'), ('json', 'invalid_manifest'),
    ('parent_id', 'binding_mismatch'), ('resource_id', 'binding_mismatch'),
    ('path', 'path_mismatch'), ('binding', 'invalid_manifest'), ('temporary', 'invalid_manifest'),
])
def test_last_image_corruption_blocks_approval_and_is_reported(review, monkeypatch, capsys, damage, category):
    f = review
    paths = [upload(f) for _ in range(3)]
    nid = create(f, paths)
    service = storage(f)
    target, meta, value = service.read_manifest(paths[-1])
    image_id = value['binding']['resource_id']
    if damage == 'file':
        target.unlink()
    elif damage == 'manifest':
        meta.unlink()
    elif damage == 'json':
        meta.write_text('{')
    elif damage == 'digest':
        data = target.read_bytes()
        target.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    elif damage == 'bytes':
        target.write_bytes(b'short')
    else:
        if damage == 'owner':
            value['owner_id'] = f.other_id
        elif damage == 'path':
            value['image_path'] = paths[0]
        elif damage == 'binding':
            del value['binding']
        elif damage == 'temporary':
            value['status'] = 'temporary'
        else:
            value['binding'][damage] += 1
        service.write_manifest(meta, value)
    before = snapshot(f)
    result = request(f, 'POST', f'notes/{nid}/approve', status=400, json={})
    assert result['error']['code'] == 'VALIDATION_ERROR'
    assert snapshot(f) == before
    with Session(f.engine) as session:
        row = session.get(f.m['community_note'], nid)
        assert row.status == 'pending' and row.reviewer_id is None and row.reviewed_at is None
    code, result = audit(f, monkeypatch, capsys)
    assert code == 1
    assert any(i['code'] == category and i['path'] == paths[-1] and
               i['records'][0]['id'] == image_id for i in result['issues']), result


def test_mixed_legacy_and_v2_notes_review_without_rewriting(review):
    f = review
    paths = [upload(f), upload(f)]
    nid = create(f, paths)
    service = storage(f)
    _, meta, value = service.read_manifest(paths[0])
    del value['manifest_version'], value['binding']
    service.write_manifest(meta, value)
    before = snapshot(f)
    data = request(f, 'POST', f'notes/{nid}/approve', json={})['data']
    assert data['status'] == 'approved' and snapshot(f) == before
    assert service.read_manifest(paths[1])[2]['binding'] == binding(nid, data['images'][1]['image_id'])


def test_postcommit_repair_requires_exact_unique_note_identity(notes, monkeypatch, capsys):
    f = notes
    paths = [upload(f), upload(f)]
    service = storage(f)
    nid = create(f, paths)
    clear_placeholders(f)
    other = create(f)
    _, meta, value = service.read_manifest(paths[1])
    original = value.pop('binding')
    del value['manifest_version']
    value['status'] = 'temporary'
    service.write_manifest(meta, value)
    image = f.m['community_note_image']
    with f.engine.begin() as conn:
        conn.execute(image.__table__.insert().values(note_id=other, image_path=paths[1], sort_order=1))
    before = snapshot(f)
    assert audit(f, monkeypatch, capsys)[1]['counts']['duplicate_reference'] == 1
    assert cli(f, monkeypatch, capsys, True)[0] == 1 and snapshot(f) == before
    with f.engine.begin() as conn:
        conn.execute(image.__table__.delete().where(image.note_id == other))
    value['owner_id'] = f.other_id
    service.write_manifest(meta, value)
    assert cli(f, monkeypatch, capsys, True)[0] == 1
    value['owner_id'] = f.uid
    service.write_manifest(meta, value)
    assert cli(f, monkeypatch, capsys, True)[1]['repaired'] == 1
    assert service.read_manifest(paths[1])[2]['binding'] == original
    assert original['parent_id'] == nid


@pytest.mark.parametrize('field', ['image_id', 'image_path', 'note_id', 'owner_id', 'legacy', 'malformed'])
def test_wrong_job_does_not_authorize_same_author_deletion(notes, monkeypatch, capsys, field):
    f = notes
    service, task, paths = deferred_delete(f, monkeypatch)
    value = service.deletions.read(task)
    assert value['version'] == 2
    second = upload(f)
    nid = create(f, [second])
    with monkeypatch.context() as patch:
        patch.setattr(NoteService, 'finish_deletion', lambda *args: None)
        mutate(f, 'DELETE', nid)
    other, = [p for p in service.deletions.tasks() if p != task]
    if field == 'legacy':
        value.pop('images')
        value.update(version=1, image_paths=paths)
    elif field == 'image_path':
        value['images'][0][field] = second
    elif field == 'image_id':
        value['images'][0][field] += 1
    elif field == 'note_id':
        value[field] = nid
    elif field == 'owner_id':
        value[field] = f.other_id
    task.write_text('{' if field == 'malformed' else json.dumps(value))
    # Keep the other valid job out of this pass. Its files must not be consumed by the forged job.
    parked = other.with_suffix('.hold')
    other.rename(parked)
    before = snapshot(f)
    for apply in (False, True):
        code, result = cli(f, monkeypatch, capsys, apply)
        assert code == 1 and result['deletion_errors'] >= 1 and snapshot(f) == before
    assert audit(f, monkeypatch, capsys)[1]['summary']['deletion_tasks'] == 1
    if field == 'image_path':
        # Test the independent retry against the original path, avoiding job-order dependence
        # once the correct task has removed both the forged path and its metadata.
        value['images'][0]['image_path'] = paths[0]
        value['images'][0]['image_id'] += 1
        task.write_text(json.dumps(value))
    parked.rename(other)
    code, result = cli(f, monkeypatch, capsys, True)
    assert code == 1 and result['deletion_completed'] == 1 and task.exists()
    assert service.paths(paths[0])[0].exists() and not service.paths(second)[0].exists()


@pytest.mark.parametrize('stage', ['image', 'manifest', 'job'])
def test_directory_failure_replays_barriers_in_order(notes, monkeypatch, stage):
    f = notes
    service, job, paths = deferred_delete(f, monkeypatch)
    target, meta = service.paths(paths[0])
    barriers = [target.parent, meta.parent, job.parent]
    failed = barriers[['image', 'manifest', 'job'].index(stage)]
    events = []
    original = service.sync_directory

    def fail(directory):
        events.append(directory)
        if directory == failed:
            raise OSError('synthetic directory failure')
        return original(directory)

    with monkeypatch.context() as patch, Session(f.engine) as session:
        patch.setattr(service, 'sync_directory', fail)
        result = service.cleanup(session, apply=True)
        assert result['deletion_errors'] == 1 and job.exists() and not target.exists()
        assert meta.exists() == (stage == 'image')
        assert events[:barriers.index(failed)+1] == barriers[:barriers.index(failed)+1]
    events.clear()
    monkeypatch.setattr(service, 'sync_directory', lambda directory: events.append(directory))
    with Session(f.engine) as session:
        assert service.cleanup(session, apply=True)['deletion_completed'] == 1
    assert events == barriers and not job.exists()


def test_two_admin_approvals_serialize_before_business_lock(review, monkeypatch):
    f = review
    nid = create(f, [upload(f), upload(f)])
    first, release, waiting = Event(), Event(), Event()
    original, locked = LocalStorageService.locked, NoteRepository.locked_note
    rows = []

    @contextmanager
    def track(self):
        if first.is_set():
            waiting.set()
        with original(self):
            yield

    def hold(self, key):
        row = locked(self, key)
        rows.append(self.session)
        if len(rows) == 1:
            first.set()
            assert release.wait(12)
        return row

    with second_admin(f) as (_, token), ThreadPoolExecutor(max_workers=2) as pool:
        monkeypatch.setattr(LocalStorageService, 'locked', track)
        monkeypatch.setattr(NoteRepository, 'locked_note', hold)
        path = f'notes/{nid}/approve'
        a = pool.submit(request, f, 'POST', path, json={})
        assert first.wait(6)
        b = pool.submit(request, f, 'POST', path, token=token, status=409, json={})
        try:
            assert waiting.wait(6) and not b.done() and len(rows) == 1
        finally:
            release.set()
        assert a.result(timeout=15)['data']['reviewer_id'] == f.admin_id
        assert b.result(timeout=15)['error']['code'] == 'INVALID_STATE'
        assert len(rows) == 2 and rows[0] is not rows[1]


def test_cleanup_waits_until_delete_commit_and_recovers(notes, monkeypatch):
    f = notes
    path = upload(f)
    nid = create(f, [path])
    ready, release, waiting = Event(), Event(), Event()
    original, soft = LocalStorageService.locked, NoteRepository.soft_delete

    @contextmanager
    def track(self):
        if ready.is_set():
            waiting.set()
        with original(self):
            yield

    def hold(self, row):
        soft(self, row)
        ready.set()
        assert release.wait(12)

    def cleanup():
        with Session(f.engine) as session:
            return storage(f).cleanup(session, apply=True)

    monkeypatch.setattr(NoteRepository, 'soft_delete', hold)
    monkeypatch.setattr(LocalStorageService, 'locked', track)
    monkeypatch.setattr(NoteService, 'finish_deletion', lambda *args: None)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(mutate, f, 'DELETE', nid)
        assert ready.wait(6)
        b = pool.submit(cleanup)
        try:
            assert waiting.wait(6) and not b.done() and storage(f).paths(path)[0].exists()
        finally:
            release.set()
        assert a.result(timeout=15)['data']['deleted']
        assert b.result(timeout=15)['deletion_completed'] == 1
    assert not storage(f).paths(path)[0].exists()


def test_missing_only_image_row_blocks_approval(review):
    f = review
    nid = create(f, [upload(f)])
    model = f.m['community_note_image']
    with f.engine.begin() as conn:
        conn.execute(model.__table__.delete().where(model.note_id == nid))
    before = snapshot(f)
    result = request(f, 'POST', f'notes/{nid}/approve', status=400, json={})
    assert result['error']['code'] == 'VALIDATION_ERROR' and snapshot(f) == before
    with Session(f.engine) as session:
        note = session.get(f.m['community_note'], nid)
        assert note.status == 'pending' and note.reviewed_at is None and note.reviewer_id is None


def test_other_note_reference_blocks_deletion_until_conflict_resolved(notes, monkeypatch, capsys):
    f = notes
    path = upload(f)
    nid = create(f, [path])
    other = create(f)
    model = f.m['community_note_image']
    with f.engine.begin() as conn:
        conn.execute(model.__table__.insert().values(note_id=other, image_path=path, sort_order=1))
    assert mutate(f, 'DELETE', nid)['data']['deleted']
    service = storage(f)
    before = snapshot(f)
    assert mutate(f, 'DELETE', other, status=400)['error']['code'] == 'VALIDATION_ERROR'
    assert cli(f, monkeypatch, capsys, True)[0] == 1 and before == snapshot(f)
    assert service.paths(path)[0].exists()
    with f.engine.begin() as conn:
        conn.execute(model.__table__.delete().where(model.note_id == other))
    assert cli(f, monkeypatch, capsys, True)[1]['deletion_completed'] == 1
    assert not service.paths(path)[0].exists()


def test_legacy_job_protects_same_path_and_reports_age(notes, monkeypatch, capsys):
    service, task, paths = deferred_delete(notes, monkeypatch)
    legacy = service.deletions.read(task)
    legacy.pop('images')
    legacy.update(version=1, image_paths=paths, created_at='2020-01-01T00:00:00Z')
    (task.parent / ('a' * 32 + '.json')).write_text(json.dumps(legacy))
    before = snapshot(notes)
    for apply in (False, True):
        code, stats = cli(notes, monkeypatch, capsys, apply)
        assert code == 1 and stats['deletion_tasks'] == stats['deletion_errors'] == 2
        assert stats['oldest_task_age_seconds'] > 0
        assert stats['deletion_paths'] == 0 and snapshot(notes) == before


def test_old_snapshot_cannot_hide_new_reference_during_retry(notes, monkeypatch):
    service, task, paths = deferred_delete(notes, monkeypatch)
    f = notes
    dish = f.m['dish']
    with Session(f.engine) as session:
        assert session.get(dish, f.ds[0]).image_path != paths[0]
        with f.engine.begin() as conn:
            conn.execute(update(dish).where(dish.dish_id == f.ds[0]).values(image_path=paths[0]))
        before = snapshot(f)
        assert service.cleanup(session, apply=True)['deletion_errors'] == 1
        assert snapshot(f) == before and task.exists()
